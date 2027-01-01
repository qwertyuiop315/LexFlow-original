"""Focused regressions on reviewed observations. These are controlled, synthetic examples."""

import base64
import io
import json

import pytest
from docx import Document
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api.counsel import router
from app.database import get_db
from app.services import counsel, software_comparison
from app.services.evidence_cards import edition


def software():
    return {
        "id": 7,
        "kind": "software",
        "review_id": 3,
        "version": "a" * 64,
        "result_hash": "b" * 64,
        "flags": [],
        "title": "测试版本",
        "cards": [
            {"id": key, "observation": observation, "limit": "限定测试文件。", "support": "原记录"}
            for key, observation in [
                ("S1", "指纹相似度 85.00%。两份作品有 23 个共同词元指纹。"),
                ("S6", "指纹覆盖率 A 60.00%，B 30.00%。"),
                ("S11", "控制流相似度为85%。"),
                ("S12", "定义与使用关系 DFG 相似度 85.00%，剩余 12 种结构。"),
                ("S22", "逻辑候选 4 对，单一数值差异 2 对。"),
                ("S25", "近似对应 3 段，保留词元 A 侧 16 个、B 侧 18 个。"),
            ]
        ],
    }


def letter(line):
    return "\n".join(
        h + "\n" + body
        for h, body in zip(
            counsel.HEADINGS["letter"], [line, "请核对记录。", "请予回复。"], strict=True
        )
    )


def check(line):
    return counsel.inspect(letter(line), "letter", [software()])


@pytest.mark.parametrize(
    "value",
    ["85%", "85.00%", "０．８５", "８５．００％", ".85", "0.8500", "85 %", " 0.85 ", "85.0％"],
)
def test_accept_equivalent(value):
    result = check(f"证据 #7 · S11  控制流相似度为{value}。")
    assert result["status"] == "PASS"
    assert result["findings"][0]["state"] == "exact"


@pytest.mark.parametrize(
    "value",
    [
        "58%",
        "85",
        "0.58",
        "0.85%",
        "85.01%",
        "85‰",
        "85段",
        "85元",
        "85个百分点",
        "85秒",
        "８６％",
        "1.85",
        "0.85001",
        "100%",
        "0%",
        "-85%",
        "850%",
        "85次",
        "8.5%",
    ],
)
def test_block_wrong_number_or_unit(value):
    result = check(f"证据 #7 · S11  控制流相似度为{value}。")
    assert result["status"] == "NEEDS_BUSINESS_REVISION"
    issue = result["findings"][0]
    assert issue["line"] == 2 and issue["key"] == "7:S11"
    assert "85%" in issue["message"]


@pytest.mark.parametrize(
    "card,body",
    [
        ("S6", "指纹覆盖率 B 60.00%，A 30.00%。"),
        ("S6", "指纹覆盖率 A 30.00%，B 60.00%。"),
        ("S6", "指纹覆盖率 A 60.00%，B 31.00%。"),
        ("S6", "指纹覆盖率 B 60.00%，B 30.00%。"),
        ("S25", "近似对应 4 段，保留词元 A 侧 16 个、B 侧 18 个。"),
        ("S25", "近似对应 3 对，保留词元 A 侧 16 个、B 侧 18 个。"),
        ("S25", "近似对应 3 段，保留词元 A 侧 16 行、B 侧 18 行。"),
        ("S25", "近似对应 3 段，保留词元 B 侧 16 个、A 侧 18 个。"),
        ("S22", "逻辑候选 2 对，单一数值差异 4 对。"),
        ("S22", "逻辑候选 4 组，单一数值差异 2 对。"),
        ("S1", "指纹相似度 85.00%。两份作品有 32 个共同词元指纹。"),
        ("S1", "指纹相似度 85.00%。两份作品有 23 行共同词元指纹。"),
        ("S11", "定义与使用关系 DFG 相似度 85.00%，剩余 12 种结构。"),
        ("S12", "控制流相似度为85%。"),
        ("S1", "控制流相似度为85%。"),
        ("S11", "指纹相似度 85%。"),
        ("S11", "控制流相似度为85%。已确定侵权。"),
        ("S99", "控制流相似度为85%。"),
    ],
)
def test_block_misattribution(card, body):
    result = check(f"证据 #7 · {card}  {body}")
    assert result["status"] == "NEEDS_BUSINESS_REVISION", result


@pytest.mark.parametrize("card", software()["cards"], ids=lambda card: card["id"])
def test_catalogue_matches_verbatim(card):
    result = check(f"证据 ＃７ · {card['id']}  {card['observation']}")
    assert result["status"] == "PASS"
    assert result["findings"][0]["state"] == "exact"


@pytest.mark.parametrize(
    "line",
    [
        "控制流相似度为85%。",
        "证据 #7 · S11  控制流相似度并非85%。",
        "证据 #7 · S11  控制流相似度为85%。因此对方抄袭。",
        "证据 #7 · S11  改写后需律师重看。",
        "证据 #7  指纹相似度 85%。",
        "证据 #7 · S11  控制流相似度为85%。\n指纹相似度 55%。",
    ],
)
def test_unattributed_claims_or_rewrites_do_not_pass(line):
    result = check(line)
    assert result["status"] != "PASS"
    assert any(item["state"] != "exact" for item in result["findings"])


def test_no_facts():
    result = counsel.inspect(letter("控制流相似度为85%。"), "letter", [])
    assert result["status"] == "NEEDS_MATERIAL"
    assert result["findings"][0]["state"] == "verify"


def test_many_references():
    result = check("证据 #7 · S11  控制流相似度为85%。\n证据 #7 · S6  指纹覆盖率 A 0.60，B 0.30。")
    assert result["status"] == "PASS"
    assert [r["key"] for r in result["findings"]] == ["7:S11", "7:S6"]


@pytest.fixture
def archived():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(router)
    with sessionmaker(bind=engine)() as db, TestClient(app) as client:
        app.dependency_overrides[get_db] = lambda: db
        for title in ("作品核验", "另一案件"):
            db.add(models.Case(title=title, claimant="甲", employer="乙"))
        report = {
            "profiles": [{"name": f"{c}.zip", "sha256": c * 64} for c in "ab"],
            "pairs": [{"left": ["src/foo.c", 11], "right": ["src/bar.c", 27]}],
            "metrics": {"similarity": 0.85, "identical_files": 2},
            "reading": "两份作品有 23 个共同词元指纹。",
            "advice": "请检查来源。",
            "professional": {
                "matched": 1,
                "changed": 0,
                "sides": [],
                "level": "测试",
                "limit": "检查原件",
                "reasons": [],
                "cautions": [],
                "expression": {
                    "shared": 0,
                    "total": 0,
                    "partial": False,
                    "baseline": False,
                    "filters": {"upstream": 0, "repeated": 0, "simple": 0},
                    "alignment": {
                        "matched_tokens": [16, 18],
                        "partial": False,
                        "pairs": [
                            {
                                "left": ["src/old.py", 2],
                                "right": ["src/new.py", 3],
                                "ends": [7, 10],
                                "sha256": ["e" * 64, "f" * 64],
                                "preview": "PRIVATE_SOURCE",
                            }
                        ],
                    },
                },
            },
        }
        report["sha256"] = software_comparison.report_digest(report)
        selected = edition(software_comparison.evidence_base(report))
        row = models.EvidenceArtifact(
            case_id=1,
            artifact_type="comparison",
            engine="os-compare-v1",
            created_by="software-comparison",
            title="示例报告",
            status="confirmed",
            source_sha256="a" * 64,
            derived_sha256=report["sha256"],
            payload=json.dumps({"software_report": report, "explanation_reviews": {"1": selected}}),
        )
        db.add(row)
        db.flush()
        db.add(models.EvidenceReview(artifact_id=row.id, decision="confirmed"))
        db.commit()
        brief = {
            "case_id": 1,
            "side": "claimant",
            "template": "memo",
            "client": "甲",
            "opponent": "乙",
            "facts": "用户陈述。",
            "goal": "核实时间。",
            "selections": [{"id": 1, "review_id": 1, "version": selected["sha256"]}],
            "trace_software": True,
        }
        yield client, db, brief, row
    engine.dispose()


@pytest.mark.parametrize("template", ["memo", "letter"])
def test_api_clickthrough_and_word(archived, template):
    client, _, brief, row = archived
    brief["template"] = template
    plan = client.post("/counsel/advice", json=brief).json()
    fact = plan["facts"][0]
    assert fact["key"] == "1:S1" and fact["case_id"] == 1 and fact["review_id"] == 1
    assert fact["version"] == brief["selections"][0]["version"]
    assert fact["result_hash"] == row.derived_sha256
    assert fact["metrics"][0]["denominator"] and fact["metrics"][0]["value"] == "85.00"
    assert fact["locations"][1]["start"] == 27
    aligned = next(item for item in plan["facts"] if item["card_id"] == "S25")
    assert [m["side"] for m in aligned["metrics"]] == ["", "A", "B"]
    assert aligned["locations"][1]["file_hash"] == "f" * 64
    assert "PRIVATE_SOURCE" not in str(plan)
    body = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=body).json()["text"]
    assert "证据 #1 · S1" in draft
    assert "证据 #1 · S25" in draft
    result = client.post("/counsel/review", json=dict(body, text=draft, export=True)).json()
    document = Document(io.BytesIO(base64.b64decode(result["docx"])))
    output = "\n".join(p.text for p in document.paragraphs)
    for item in [
        "技术事实索引",
        "85.00%",
        "src/foo.c:11",
        "src/bar.c:27",
        "src/old.py:2–7",
        "src/new.py:3–10",
        "f" * 64,
        fact["version"],
        row.derived_sha256,
    ]:
        assert item in output
    assert "PRIVATE_SOURCE" not in output
    edit = draft.replace("85.00%", "58%")
    result = client.post("/counsel/review", json=dict(body, text=edit, export=True)).json()
    assert result["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in result


@pytest.mark.parametrize("template", ["memo", "letter"])
def test_deselect_auto_citation(archived, template):
    client, _, brief, _ = archived
    brief.update(template=template, trace_software=False)
    plan = client.post("/counsel/advice", json=brief).json()
    body = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=body).json()["text"]
    assert plan["facts"] and "证据 #1 · S1" not in draft and "85.00%" not in draft
    bad = "\n\n" + draft + "\n证据 #1 · S1  指纹相似度 58%。"
    result = client.post("/counsel/review", json=dict(body, text=bad, export=True)).json()
    assert result["status"] == "NEEDS_BUSINESS_REVISION" and "docx" not in result
    assert result["findings"][-1]["line"] == len(bad.split("\n"))


@pytest.mark.parametrize(
    "change", ["case", "review", "version", "withdrawn", "changed_report", "changed_source"]
)
def test_live_version_gate(archived, change):
    client, db, brief, row = archived
    plan = client.post("/counsel/advice", json=brief).json()
    request = {"brief": brief, "version": plan["version"], "approved": True}
    draft = client.post("/counsel/draft", json=request).json()["text"]
    if change == "case":
        brief["case_id"] = 2
    if change == "review":
        brief["selections"][0]["review_id"] = 2
    if change == "version":
        brief["selections"][0]["version"] = "d" * 64
    if change == "withdrawn":
        db.add(models.EvidenceReview(artifact_id=row.id, decision="rejected"))
    if change == "changed_source":
        row.source_sha256 = "e" * 64
    if change == "changed_report":
        payload = json.loads(row.payload)
        payload["software_report"]["metrics"]["similarity"] = 0.58
        row.payload = json.dumps(payload)
    db.commit()
    response = client.post("/counsel/review", json=dict(request, text=draft, export=True))
    assert response.status_code == 409


def test_trailing_citation_and_missing_ratio():
    from app.services.counsel_facts import catalogue

    assert check("控制流相似度为58%（证据 #7 · S11）")["status"] == "NEEDS_BUSINESS_REVISION"
    row = software()
    row["cards"][0]["observation"] = (
        "指纹相似度 不适用。两份作品有 9 个共同词元指纹。其中 9 个也见于上游，余下 0 个。"
    )
    assert [m["name"] for m in catalogue([row])[0]["metrics"]] == [
        "共同词元指纹",
        "上游指纹",
        "剩余指纹",
    ]
