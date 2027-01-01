"""Case-scoped component attribution, review revisions and independent offline verification."""

import base64
import io
import json
import zipfile
from hashlib import sha256

import pytest
from openpyxl import load_workbook
from test_software_comparison import URL, bundle
from test_software_comparison import client_db as client_db
from test_software_p2 import unpack, verify

from app.api import counsel, software_tools
from app.services import software_attribution as attribution
from app.services.software_comparison import report_digest

COMMON = b"""function computeTotal(order, coefficient) {
  const subtotal = order.subtotal * coefficient;
  const grand = order.base + subtotal;
  return grand - order.rebate;
}
"""
OWN = b"""function remainingBalance(amount) {
  const balance = amount - this.credits;
  return balance + this.offset;
}
"""


def manifest(dep="1.2.3"):
    return {
        "package.json": b'{"name":"store","license":"MIT","dependencies":{"money":"^1"}}',
        "package-lock.json": json.dumps(
            {
                "lockfileVersion": 3,
                "packages": {
                    "": {"dependencies": {"money": "^1"}},
                    "node_modules/money": {"version": dep},
                },
            }
        ).encode(),
        "NOTICE": b"Copyright 2025 Example Project",
    }


def fixtures():
    return {
        "left": ("a.zip", bundle({"sales.js": COMMON + OWN, **manifest()})),
        "right": ("b.zip", bundle({"src/new.js": COMMON + OWN, **manifest()})),
        "baseline": (
            "base.zip",
            bundle({"lib.js": COMMON, "package.json": b'{"name":"money","version":"1.2.3"}'}),
        ),
    }


def test_integration(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(software_tools.router)
    client.app.include_router(counsel.router)
    files = fixtures()
    req = client.post(URL, files=files, data={"case_id": 1, "attribution": True})
    assert req.status_code == 200, req.text[:350]
    result = req.json()
    report = result["report"]
    aid = result["artifact_id"]
    data = report["attribution"]
    assert report_digest(report) == report["sha256"]
    assert data["summary"] == {
        "shared": 7,
        "automatic": 4,
        "excluded": 4,
        "remaining": 3,
        "unknown": False,
    }
    row = next(r for r in data["regions"] if r["eligible"])
    assert row["sources"][0]["components"] == [{"name": "money", "version": "1.2.3"}]
    assert "order.subtotal" in result["attribution_preview"][row["id"]][2][1]
    assert "order.subtotal" not in str(report)
    assert data["sides"][0]["packages"][0]["version"] == "1.2.3"
    assert not data["sides"][0]["packages"][0]["files"]
    assert data["sides"][0]["notices"]
    assert result["explanation"]["cards"][-1]["id"] == "S26"
    assert data["sides"][1]["inventory"]
    assert report["profiles"][0]["sha256"] == sha256(files["left"][1]).hexdigest()
    path = f"{URL}/cases/1/{aid}"

    def approve(result):
        info = result["explanation"]
        response = client.post(
            f"/evidence-artifacts/{aid}/reviews",
            json={
                "decision": "confirmed",
                "explanation_sha256": info["sha256"],
                "explanation_tip": info["tip"],
            },
        )
        assert response.status_code == 200
        return {"explanation_sha256": info["sha256"], "review_id": response.json()["id"]}

    old = approve(result)
    record = client.get("/counsel/cases/1").json()["records"][0]
    brief = {
        "case_id": 1,
        "client": "甲",
        "opponent": "乙",
        "facts": "提交程序。",
        "goal": "请求核对来源。",
        "template": "letter",
        "side": "claimant",
        "trace_software": True,
        "selections": [{k: record[k] for k in ("id", "review_id", "version")}],
    }
    plan = client.post("/counsel/advice", json=brief).json()
    fact = next(f for f in plan["facts"] if f["card_id"] == "S26")
    assert [location["side"] for location in fact["locations"]] == ["A", "B", "U"]
    params = {"brief": brief, "version": plan["version"], "approved": True}
    text = client.post("/counsel/draft", json=params).json()["text"]
    assert "上游扣除 4 行" in text
    check = client.post(
        "/counsel/review",
        json=dict(params, text=text.replace("上游扣除 4 行", "上游扣除 6 行"), export=True),
    ).json()
    assert check["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in check
    edit = {
        "expected_sha256": report["sha256"],
        "action": "retain",
        "region": row["id"],
        "reason": "待查最早来源",
        "reviewer": "张",
    }
    assert client.post(f"{URL}/cases/2/{aid}/attribution", json=edit).status_code == 404
    assert client.post(path + "/attribution", json=dict(edit, reason="  ")).status_code == 422
    assert (
        client.post(
            path + "/attribution",
            json=dict(edit, region=next(r["id"] for r in data["regions"] if not r["eligible"])),
        ).status_code
        == 422
    )
    revised = client.post(path + "/attribution", json=edit)
    assert revised.status_code == 200, revised.text[:200]
    updated = revised.json()
    new = updated["report"]
    assert new["metrics"] == report["metrics"] and updated["status"] == "pending_review"
    assert new["attribution"]["summary"]["remaining"] == 7
    assert new["attribution"]["history"][0]["parent"] == report["sha256"]
    assert "attribution_preview" not in updated
    assert client.post(path + "/attribution", json=edit).status_code == 409
    assert client.post(path + "/delivery", json=old).status_code == 409
    assert (
        client.post(
            f"/evidence-artifacts/{aid}/reviews",
            json={
                "decision": "confirmed",
                "explanation_sha256": old["explanation_sha256"],
                "explanation_tip": result["explanation"]["tip"],
            },
        ).status_code
        == 409
    )
    assert client.post("/counsel/draft", json=params).status_code == 409
    assert not client.get("/counsel/cases/1").json()["records"]
    edit.update(expected_sha256=new["sha256"], action="restore", reason="已核对上游原件")
    final = client.post(path + "/attribution", json=edit).json()
    current = final["report"]
    assert len(current["attribution"]["history"]) == 2
    assert current["attribution"]["summary"] == data["summary"]
    assert current["sha256"] != report["sha256"]
    unpack(client, current, tmp_path)
    replay = verify(tmp_path, files, current["sha256"])
    assert replay.returncode == 0, (replay.stdout, replay.stderr)
    assert "通过" in json.loads(replay.stdout)["attribution"]
    stored = json.loads((tmp_path / "report.json").read_text(encoding="utf8"))
    stored["attribution"]["regions"][0]["lines"] += 1
    stored["sha256"] = report_digest(stored)
    (tmp_path / "report.json").write_text(json.dumps(stored), encoding="utf8")
    assert verify(tmp_path, files, stored["sha256"]).returncode != 0
    delivery = client.post(path + "/delivery", json=approve(final))
    assert delivery.status_code == 200
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(delivery.json()["archive"]))) as archive:
        assert json.loads(archive.read("references.json"))["regions"] == data["regions"]
        assert json.loads(archive.read("components.json"))["report_sha256"] == current["sha256"]
        assert b"order.subtotal" not in archive.read("references.json")
        sheets = load_workbook(io.BytesIO(archive.read("evidence.xlsx"))).sheetnames
        assert {"上游区间", "组件清单", "调整记录", "许可声明"} <= set(sheets)


def test_no_sources_names_do_not_subtract(client_db):
    client, _ = client_db
    files = {"left": ("a.zip", bundle(manifest())), "right": ("b.zip", bundle(manifest("2.3.4")))}
    assert client.post(URL, files=files).status_code == 422
    req = client.post(URL, files=files, data={"attribution": True})
    assert req.status_code == 200, req.text[:200]
    data = req.json()["report"]["attribution"]
    assert data["summary"]["excluded"] == 0 and data["summary"]["unknown"]
    assert data["variants"]["money"] == {"A": ["1.2.3"], "B": ["2.3.4"]}
    assert not data["regions"]


def test_github_commit_and_lockfile_preserved(client_db, monkeypatch):
    from app.services import software_github

    client, _ = client_db
    sha = "e" * 40

    def fetch(key):
        root = f"unit-{sha}/"
        return (
            (
                "acme-unit-" + sha[:12] + ".zip",
                bundle(
                    {
                        root + "index.js": COMMON,
                        root + "package.json": b'{"dependencies":{"money":"1.2.3"}}',
                    }
                ),
            ),
            {"url": "https://github.com/" + key[0], "commit": sha, "ref": key[1]},
        )

    monkeypatch.setattr(software_github, "fetch", fetch)
    data = {
        "attribution": True,
        "left_url": "https://github.com/acme/unit",
        "left_more": "https://github.com/acme/two",
    }
    req = client.post(URL, files={"right": fixtures()["right"]}, data=data)
    assert req.status_code == 200, req.text[:200]
    report = req.json()["report"]
    assert [r["commit"] for r in report["profiles"][0]["repositories"]] == [sha, sha]
    rows = report["attribution"]["sides"][0]["packages"]
    assert len(rows) == 2 and all(r["manifest"].startswith("repos/acme--") for r in rows)


@pytest.mark.parametrize("conflict", ["other_lock", "installed", "multi", "absent", "parse_error"])
def test_non_unique_or_untrusted(conflict):
    files = {"lib.js": COMMON, **manifest()}
    right = {**files, **manifest("1.2.4" if conflict == "other_lock" else "1.2.3")}
    up = {"lib.js": COMMON, "package.json": b'{"name":"money","version":"1.2.3"}'}
    if conflict == "multi":
        up["second.js"] = COMMON
    if conflict == "installed":
        files["node_modules/money/package.json"] = b'{"name":"money","version":"3.0.0"}'
    if conflict == "parse_error":
        files["package-lock.json"] = b"{"
    inputs = [("a.zip", bundle(files)), ("b.zip", bundle(right))]
    if conflict != "absent":
        inputs.append(("u.zip", bundle(up)))
    result = attribution.analyze(inputs)
    assert result["summary"]["excluded"] == 0 and result["summary"]["remaining"] == 4
    if conflict == "multi":
        assert len(result["regions"][0]["sources"]) == 2
    elif conflict in ("other_lock", "installed"):
        assert result["regions"][0]["conflicts"] == ["money"]
    elif conflict == "parse_error":
        assert result["partial"]
    assert not result["regions"][0]["eligible"]
    assert bool(result["file_matches"]) == (conflict != "absent")


def test_local_license_files_and_duplicate_paths():
    data = bundle(
        {"许可证.txt": b"MIT License", "版权声明.md": "版权所有 2025 示例".encode(), "x.js": COMMON}
    )
    files, skip = attribution.read_snapshot("project.zip", data)
    assert not skip
    declarations = attribution.notices.analyze(files)["notices"]
    assert {d["path"] for d in declarations} == {"许可证.txt", "版权声明.md"}
    with pytest.raises(ValueError, match="重复路径"):
        attribution.read_snapshot(
            "dup.zip", bundle({"package.json": b"{}", "./package.json": b"{}"})
        )


def test_empty_or_unsupported_zip_cannot_masquerade_as_a_scan():
    with pytest.raises(ValueError, match="没有可核对"):
        attribution.read_snapshot("project.zip", bundle({"unknown.bin": b"nothing"}))


def test_dual_lock_and_vendor_code_replay():
    root = {"package.json": b'{"name":"money","version":"1.2.3"}', "src/money.js": COMMON}
    pnpm = b"""lockfileVersion: '9.0'
importers:
  .:
    dependencies:
      money:
        specifier: ^1
        version: 1.2.3
packages:
  money@1.2.3: {}
snapshots:
  money@1.2.3: {}
"""
    a = {
        "package.json": manifest()["package.json"],
        "pnpm-lock.yaml": pnpm,
        "node_modules/money/lib.js": COMMON,
        "node_modules/money/package.json": root["package.json"],
    }
    b = {**manifest(), "vendor/money.js": COMMON}
    snaps = [
        (f"{role}.zip", bundle(files)) for role, files in zip("abu", (a, b, root), strict=True)
    ]
    data = attribution.analyze(snaps)
    assert data["summary"]["excluded"] == 4
    assert data["regions"][0]["left"]["components"] == [{"name": "money", "version": "1.2.3"}]
    assert data["sides"][0]["packages"][0]["installed_version"] == "1.2.3"
    assert data["sides"][0]["packages"][0]["line_path"] == "pnpm-lock.yaml"
    doc = {"attribution": data}
    attribution.replay(doc, snaps, report_digest)
    attribution.adjust(
        data,
        {
            "region": data["regions"][0]["id"],
            "action": "retain",
            "reason": "核查",
            "reviewer": "复核人",
            "at": "2026-12-31T12:00:00Z",
            "parent": report_digest(doc),
        },
    )
    attribution.replay(doc, snaps, report_digest)
    data["history"][0]["parent"] = "0" * 64
    with pytest.raises(ValueError, match="父版本"):
        attribution.replay(doc, snaps, report_digest)
