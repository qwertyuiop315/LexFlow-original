"""Attribution in adopted-review delivery. No network, database or OS engine."""

import base64
import copy
import json
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from docx import Document
from openpyxl import load_workbook

from app.services.software_attribution import adjust, analyze, exports
from app.services.software_p7 import delivery

SOURCE = b"""const total = quantity * price;
const fee = total * 0.12;
const balance = total - fee;
"""


def _archive(version="1.0.0"):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr("release/=fees.js", SOURCE)
        z.writestr(
            "release/package.json",
            json.dumps(
                {
                    "name": "library",
                    "version": version,
                    "license": "MIT",
                    "dependencies": {"fees": "^2.0.0"},
                },
                indent=2,
            ),
        )
        z.writestr(
            "release/package-lock.json",
            json.dumps(
                {
                    "lockfileVersion": 3,
                    "packages": {
                        "": {"dependencies": {"fees": "^2.0.0"}},
                        "node_modules/fees": {"version": "2.4.0"},
                    },
                },
                indent=2,
            ),
        )
        z.writestr("release/LICENSE", "Apache License Version 2.0")
    return data.getvalue()


def _report(*materials):
    snapshots = [(name + ".zip", blob) for name, blob in zip("ABU", materials, strict=False)]
    return {
        "profiles": [
            {"name": name, "sha256": sha256(blob).hexdigest()} for name, blob in snapshots
        ],
        "attribution": analyze(snapshots),
        "reading": "范围",
        "advice": "核对",
        "pairs": [],
        "limits": "测试限制",
        "sha256": "a" * 64,
    }


def _adjust(data, action="retain"):
    adjust(
        data,
        {
            "region": data["regions"][0]["id"],
            "action": action,
            "reason": "=2+3",
            "reviewer": "核对人",
            "at": "2026-01-10T00:00:00Z",
            "parent": "b" * 64,
        },
    )


def _delivery(monkeypatch, report):
    monkeypatch.setattr(
        delivery, "package", lambda _: {"archive": base64.b64encode(b"verifier").decode()}
    )
    review = SimpleNamespace(id=6, reviewer="复核", reviewed_at="2026-01-10", note="通过")
    result = {"artifact_id": 9, "explanation": {"cards": [], "sha256": "d" * 64}, "report": report}
    delivered = delivery.build(12, result, review)
    raw = base64.b64decode(delivered["archive"])
    assert sha256(raw).hexdigest() == delivered["sha256"]
    with ZipFile(BytesIO(raw)) as z:
        files = {name: z.read(name) for name in z.namelist()}
    for line in files["manifest.sha256"].decode().splitlines():
        digest, name = line.split("  ")
        assert sha256(files[name]).hexdigest() == digest
    return files


def test_adopted_archive_has_traceable_components_and_references(monkeypatch):
    report = _report(*[_archive()] * 3)
    _adjust(report["attribution"])
    original = copy.deepcopy(report)
    files = _delivery(monkeypatch, report)
    assert report == original == json.loads(files["report.json"])
    components = json.loads(files["components.json"])
    refs = json.loads(files["references.json"])
    assert components["materials"] == refs["materials"]
    assert [m["role"] for m in refs["materials"]] == ["A", "B", "U"]
    assert refs["materials"][0]["sha256"] == report["profiles"][0]["sha256"]
    assert components["report_sha256"] == refs["report_sha256"] == report["sha256"]
    assert components["sides"][1]["packages"][0]["purl"] == "pkg:npm/fees@2.4.0"
    assert refs["regions"] == report["attribution"]["regions"]
    assert refs["history"] == report["attribution"]["history"]
    assert not refs["regions"][0]["excluded"]
    assert refs["regions"][0]["sources"][0]["sha256"] == sha256(SOURCE).hexdigest()
    assert SOURCE not in files["references.json"]
    workbook = load_workbook(BytesIO(files["evidence.xlsx"]))
    assert {
        "组件清单",
        "上游区间",
        "区间引用",
        "许可声明",
        "调整记录",
        "归因文件摘要",
        "覆盖提示",
    } <= set(workbook.sheetnames)
    assert workbook["上游区间"]["E2"].value == "保留"
    assert workbook["区间引用"]["G2"].value == sha256(SOURCE).hexdigest()
    assert workbook["区间引用"]["B4"].value == "U"
    assert (
        workbook["调整记录"]["D2"].value == "=2+3" and workbook["调整记录"]["D2"].data_type == "s"
    )
    assert workbook["调整记录"]["G2"].value == "b" * 64
    assert len(list(workbook["许可声明"].values)) > 1
    text = "\n".join(p.text for p in Document(BytesIO(files["report.docx"])).paragraphs)
    assert "共同源码 3 行" in text and "当前扣除 0 行" in text
    assert "人工保留" in text and "许可" in text and "release/=fees.js" in text
    assert files["report.pdf"].startswith(b"%PDF-")


def test_unrequested_attribution_has_no_new_delivery_files(monkeypatch):
    report = _report(*[_archive()] * 2)
    del report["attribution"]
    files = _delivery(monkeypatch, report)
    assert "components.json" not in files and "references.json" not in files
    assert "组件清单" not in load_workbook(BytesIO(files["evidence.xlsx"])).sheetnames


@pytest.mark.parametrize("upstream,warning", [(False, "缺少可核查的上游源码"), (True, "版本冲突")])
def test_summary_warning_and_coverage(upstream, warning):
    report = _report(_archive(), _archive(), *([_archive("2.0.0")] if upstream else []))
    parts = []
    tables = {}
    attachments = exports.extend(report, parts, tables)
    assert warning in "\n".join(p for _, p in parts)
    refs = json.loads(attachments["references.json"])
    assert refs["summary"]["excluded"] == 0
    assert len(refs["sides"]) == len(refs["coverage"]) == len(refs["materials"])
    assert len(tables["覆盖提示"]) > len(refs["sides"]) + 1


def test_text_length_is_bounded_but_json_keeps_every_event():
    report = _report(*[_archive()] * 3)
    data = report["attribution"]
    for _ in range(20):
        _adjust(data)
        _adjust(data, "restore")
    data["history"][-1]["reason"] = "核对材料" * 125
    parts = []
    tables = {}
    files = exports.extend(report, parts, tables)
    text = "\n".join(p for _, p in parts)
    assert len(text) < 2200 and "恢复自动扣除" in text
    assert json.loads(files["references.json"])["history"] == data["history"]
    assert len(tables["调整记录"]) == 41


def test_installed_versions_are_not_labelled_as_locked():
    data = BytesIO(_archive())
    with ZipFile(data, "a") as z:
        z.writestr(
            "release/node_modules/fees/package.json",
            json.dumps({"name": "fees", "version": "3.1.0"}),
        )
        z.writestr(
            "release/node_modules/unused/package.json",
            json.dumps({"name": "unused", "version": "1.0.0"}),
        )
    report = _report(data.getvalue(), _archive(), _archive())
    parts = []
    tables = {}
    exports.extend(report, parts, tables)
    headers, *rows = tables["组件清单"]
    items = {r[2]: dict(zip(headers, r, strict=False)) for r in rows if r[0] == "A"}
    assert items["fees"]["版本"] == "2.4.0"
    assert items["fees"]["实装版本"] == "3.1.0" and items["fees"]["与锁定记录冲突"] == "是"
    assert items["unused"]["性质"] == "仅有安装文件" and items["unused"]["已锁定"] == "否"
    assert any("安装清单与锁定记录不一致" in value for _, value in parts)
