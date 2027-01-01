"""Integrated workbench checks with a real database, Word packages and selected reviews."""

import base64
import io
import json
import re
from hashlib import sha256
from zipfile import ZipFile

import pytest
from docx import Document
from test_p0_counsel_facts import archived as archived

from app import models
from app.services import counsel
from app.services.cases import lifecycle
from app.services.evidence_cards import digest, edition
from app.services.repository_index import matches


def draft(client, brief, template="claim"):
    brief = dict(
        brief, template=template, side="respondent" if template == "defense" else "claimant"
    )
    plan = client.post("/counsel/advice", json=brief).json()
    body = {"brief": brief, "version": plan["version"], "approved": True}
    text = client.post("/counsel/draft", json=body).json()["text"]
    return dict(body, text=text), plan


def edited(body):
    text = re.sub(r"【待[^】]*】", "（示例）", body["text"])
    if body["brief"]["template"] == "memo":
        text = text.replace("（待核实）", "")
        text = (
            text[: text.index("四、初步研判")]
            + "四、初步研判\n据现有材料尚无法判断。\n\n五、核验与补强顺序\n应取得两侧底稿。\n\n六、适用依据\n另附依据。"
        )
    return dict(body, text=text)


def review(client, body, **changes):
    return client.post("/counsel/review", json=dict(body, **changes)).json()


def release(client, body, preview, **changes):
    args = dict(body, preview_digest=preview.get("digest", "0" * 64), confirmed=True)
    return client.post("/counsel/release", json={**args, **changes})


@pytest.mark.parametrize("template", counsel.FORMATS)
def test_same_gate_and_separate_word_packages(archived, template):
    client, db, brief, row = archived
    body, plan = draft(client, brief, template)
    assert "证据 #1 · S1 " in body["text"] and "85.00%" in body["text"]
    preflight = review(client, body, export=True)
    assert preflight["checks"]["placeholders"] > 0
    assert preflight["checks"]["technical"] == "exact"
    assert not preflight["external"]["ready"] and "docx" in preflight
    assert release(client, body, preflight["external"]).status_code == 409
    bad = review(client, body, text=body["text"].replace("85.00%", "58%"), export=True)
    assert bad["checks"]["technical"] == "conflict" and bad["checks"]["structure"] == "pass"
    assert not bad["external"]["ready"] and "docx" not in bad
    body = edited(body)
    checked = review(client, body, export=True)
    preview = checked["external"]
    assert preview["ready"], (preview, checked["actions"], body["text"])
    inside = Document(io.BytesIO(base64.b64decode(checked["docx"])))
    assert "src/old.py:2" in "\n".join(p.text for p in inside.paragraphs)
    response = release(client, body, preview)
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    data = base64.b64decode(response.json()["docx"])
    doc = Document(io.BytesIO(data))
    assert doc.paragraphs[0].text == plan["title"]
    assert "\n".join(p.text for p in doc.paragraphs[1:]).replace("\n", "") == preview[
        "preview"
    ].replace("\n", "")
    with ZipFile(io.BytesIO(data)) as package:
        assert not any(
            name.startswith(("word/footer", "word/header")) for name in package.namelist()
        )
        xml = "\n".join(
            package.read(name).decode() for name in package.namelist() if name.endswith(".xml")
        )
        for private in (
            "LexFlow",
            "未签发",
            "初稿",
            "附页",
            "判断边界",
            "支持范围",
            "证据 #",
            "S25  ",
            "示例报告",
            "核验原因",
            "src/",
            "PRIVATE_SOURCE",
            row.derived_sha256,
            plan["version"],
        ):
            assert private not in xml
        assert "85.00%" in xml
    assert db.query(models.CounselDraft).count() == 0


@pytest.mark.parametrize("template", counsel.FORMATS)
def test_even_without_auto_quote(archived, template):
    client, _, brief, _ = archived
    body, plan = draft(client, dict(brief, trace_software=False), template)
    assert plan["facts"] and "85.00%" not in body["text"]
    altered = body["text"] + "\n证据 #1 · S1  指纹相似度为58%。"
    result = review(client, body, text=altered, export=True)
    assert result["checks"]["technical"] == "conflict" and "docx" not in result
    no_ref = review(client, body, text=body["text"] + "\n匹配词元 15 个。")
    assert no_ref["checks"]["technical"] == "verify" and not no_ref["external"]["ready"]


@pytest.mark.parametrize(
    "marker",
    [
        r"C:\案件\甲方\起草",
        r"\\server\share\memo",
        "/srv/cases/draft",
        "src/alpha.ts:13",
        "压缩包.zip",
        "私有文件．ｐｙ",
        "内部备注",
        "复核 ＃１９３",
        "【待确认】",
        "解释版本",
        "未签发",
        "LexFlow",
        "TODO",
        "d" * 64,
        "https://github.com/example/hidden",
        "证据 #1 · S25  近似对应 2 段，保留词元 A 侧 16 个、B 侧 18 个。",
        "待核验",
        "整个仓库完全一致。",
        "对应区间 32 段。",
        "必然胜诉",
    ],
)
def test_never_release_unresolved_or_private_lines(archived, marker):
    client, _, brief, _ = archived
    body, _ = draft(client, brief)
    body = edited(body)
    body["text"] += "\n" + marker
    public = review(client, body)["external"]
    assert not public["ready"] and "digest" not in public and public["blocks"]
    assert release(client, body, public).status_code == 409


def test_explicit_confirmation_and_bound_text(archived):
    client, db, brief, row = archived
    body, _ = draft(client, brief, "letter")
    body = edited(body)
    preview = review(client, body)["external"]
    assert preview["ready"]
    assert client.post("/counsel/release", json=body).status_code == 422
    assert release(client, body, preview, confirmed=False).status_code == 422
    assert release(client, body, preview, text=body["text"] + "。").status_code == 409
    assert release(client, body, preview, preview_digest="0" * 64).status_code == 409
    db.add(models.EvidenceReview(artifact_id=row.id, decision="rejected"))
    db.commit()
    assert release(client, body, preview).status_code == 409


def test_no_evidence_no_public_draft(archived):
    client, _, brief, _ = archived
    body, _ = draft(client, dict(brief, selections=[]), "letter")
    result = review(client, edited(body), export=True)
    assert result["checks"]["evidence"] == "missing" and "docx" in result
    assert not result["external"]["ready"]


def test_versions_pagination_restore_and_case_isolation(archived):
    client, db, brief, row = archived
    body, _ = draft(client, brief)
    assert client.get("/counsel/cases/1").json()["history"] == {"items": [], "more": False}
    first = client.post("/counsel/drafts", json=body).json()
    assert first["source_id"] is None
    original = body["text"]
    for change in range(21):
        newer = dict(body, source_id=first["id"], text=original + f"\n补充原文 {change}")
        item = client.post("/counsel/drafts", json=newer).json()
        assert item["source_id"] == first["id"]
    assert db.query(models.AIOutput).count() == 0
    assert db.query(models.CounselDraft).count() == 22
    page = client.get("/counsel/cases/1").json()["history"]
    assert page["more"] and len(page["items"]) == 20 and page["items"][0] == item
    assert brief["facts"] not in str(page) and "补充原文" not in str(page)
    root = "/counsel/cases/1/drafts"
    earlier = client.get(root, params={"before": page["items"][-1]["id"]}).json()
    assert len(earlier["items"]) == 2 and earlier["items"][-1] == first and not earlier["more"]
    route = root + f"/{first['id']}"
    assert client.get(route.replace("cases/1", "cases/2")).status_code == 404
    restored = client.get(route)
    assert restored.headers["Cache-Control"] == "no-store"
    assert restored.json()["text"] == original and restored.json()["brief"] == body["brief"]
    assert "confirmed" not in restored.json() and "external" not in restored.json()
    other, _ = draft(client, dict(brief, selections=[], case_id=2))
    assert (
        client.post("/counsel/drafts", json=dict(other, source_id=first["id"])).status_code == 404
    )
    assert client.post("/counsel/drafts", json=dict(body, text="  ")).status_code == 422
    row.status = "superseded"
    db.commit()
    assert client.get(route).status_code == 409
    assert client.get(route + "/preview").json() == {"text": original}
    assert client.post("/counsel/drafts", json=body).status_code == 409
    assert db.query(models.CounselDraft).count() == 22


def test_immutable_draft_integrity_and_case_lifecycle(archived):
    client, db, brief, _ = archived
    body, _ = draft(client, dict(brief, selections=[]))
    item = client.post("/counsel/drafts", json=body).json()
    route = "/counsel/cases/1/drafts/" + str(item["id"])
    case = db.get(models.Case, 1)
    lifecycle.archive_case(db, case)
    assert client.get(route).status_code == 404
    assert client.get(route + "/preview").status_code == 404
    lifecycle.restore_case(db, case)
    assert client.get(route).json()["text"] == body["text"]
    saved = db.get(models.CounselDraft, item["id"])
    saved.snapshot = saved.snapshot.replace("用户陈述", "覆盖陈述")
    db.commit()
    assert (
        client.get(route).status_code == 409 and client.get(route + "/preview").status_code == 409
    )
    lifecycle.archive_case(db, case)
    lifecycle.permanently_delete_case(db, case, case.title)
    assert db.query(models.CounselDraft).count() == 0


def test_s27_selected_function_and_retained_sources(archived, tmp_path, monkeypatch):
    client, db, brief, row = archived
    monkeypatch.setenv("LEXFLOW_REPOSITORY_ROOT", str(tmp_path))
    data = [b"PRIVATE_SOURCE A", b"PRIVATE_SOURCE B"]

    def function(side, idx):
        return {
            "side": side,
            "path": f"lib/{side}.c",
            "start": 7 + idx,
            "end": 18 + idx,
            "digest": sha256(data[idx]).hexdigest(),
        }

    report = {
        "case_id": 1,
        "index_id": "b" * 32,
        "revision": 2,
        "query": 3,
        "position": 0,
        "retained": True,
        "origins": {"A": {}, "B": {}},
        "left": function("A", 0),
        "right": function("B", 1),
        "verification": {
            "ranges": [{"left": [7, 11], "right": [8, 12]}, {"left": [13, 18], "right": [14, 19]}],
            "matched_tokens": 32,
        },
    }
    selected = edition(matches.base_for(report))
    row.engine = matches.ENGINE
    row.source_sha256 = report["left"]["digest"]
    row.derived_sha256 = digest(report)
    row.payload = json.dumps({"repository_match": report, "explanation_reviews": {"1": selected}})
    matches.save_bytes(db, row, data)
    db.commit()
    brief["selections"][0]["version"] = selected["sha256"]
    body, plan = draft(client, brief, "defense")
    fact = plan["facts"][0]
    assert fact["card_id"] == "S27"
    assert [(m["name"], m["value"], m["unit"]) for m in fact["metrics"]] == [
        ("已定位对应区间", "2", "段"),
        ("匹配词元", "32", "个"),
    ]
    assert [(loc["path"], loc["start"], loc["end"]) for loc in fact["locations"]] == [
        ("lib/A.c", 7, 11),
        ("lib/B.c", 8, 12),
        ("lib/A.c", 13, 18),
        ("lib/B.c", 14, 19),
    ]
    assert "PRIVATE_SOURCE" not in str(plan)
    assert "证据 #1 · S27  已定位对应区间 2 段，匹配词元 32 个。" in body["text"]
    result = review(client, edited(body), export=True)
    assert result["external"]["ready"]
    internal = Document(io.BytesIO(base64.b64decode(result["docx"])))
    output = "\n".join(p.text for p in internal.paragraphs)
    assert all(
        span in output
        for span in ("lib/A.c:7–11", "lib/B.c:8–12", "lib/A.c:13–18", "lib/B.c:14–19")
    )
    assert "lib/A.c:7–18" not in output and "lib/B.c:8–19" not in output
    for old, new in [("2 段", "12 段"), ("32 个", "32 行"), ("32 个", "2 个"), ("2 段", "2 组")]:
        bad = review(client, body, text=body["text"].replace(old, new), export=True)
        assert bad["checks"]["technical"] == "conflict" and "docx" not in bad
    receipt = release(client, edited(body), result["external"]).json()["release"]
    releases = "/counsel/cases/1/releases"
    detail = releases + "/" + str(receipt["id"])
    assert not client.get(detail).json()["affected"]
    db.query(models.RepositoryMatchSource).filter_by(side="A").one().data = b"changed"
    db.commit()
    assert client.get("/counsel/cases/1").json()["unavailable"] == 1
    assert release(client, edited(body), result["external"]).status_code == 409
    (affected,) = client.get(releases + "?review_id=1&evidence_id=1&affected=true").json()["items"]
    assert affected["id"] == receipt["id"]
    assert client.get(detail).json()["affected"]
