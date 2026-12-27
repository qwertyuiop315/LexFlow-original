from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.agents import p1_workflow
from app.services.facts.extraction import discard_unreviewed_fact_drafts
from app.services.issues.identification import discard_unreviewed_issue_suggestions


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _case() -> models.Case:
    return models.Case(
        title="事实质量测试",
        case_type="建设工程合同纠纷",
        claimant="甲方",
        employer="乙方",
    )


def test_local_fact_fallback_keeps_context_and_limits_fragmentation(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    result = p1_workflow.fact_extraction(
        _case(),
        "甲方于2025年3月12日与乙方签订施工合同并支付首期款；乙方随后进场施工。\n\n"
        "双方因工程延期发生争议，甲方发出催告后主张解除合同。",
    )

    assert 1 <= len(result["key_facts"]) <= 8
    assert any(
        "签订施工合同" in item["content"] and "支付首期款" in item["content"]
        for item in result["key_facts"]
    )
    assert all(len(item["content"]) >= 8 for item in result["key_facts"])


def test_fact_output_deduplicates_overlapping_items(monkeypatch):
    payload = {
        "case_summary": "摘要",
        "parties": {"claimant": "甲方", "employer": "乙方", "other_parties": []},
        "key_facts": [
            {
                "category": "合同关系",
                "content": "甲方与乙方签订施工合同并支付首期款。",
                "confidence": "高",
                "source": "材料",
            },
            {
                "category": "合同关系",
                "content": "甲方与乙方签订施工合同。",
                "confidence": "中",
                "source": "材料",
            },
            {
                "category": "履行情况",
                "content": "乙方进场施工。",
                "confidence": "高",
                "source": "材料",
            },
        ],
        "timeline": [],
        "pending_facts": ["核验合同原件", "核验合同原件"],
        "fact_confidence": "中",
    }
    monkeypatch.setattr(p1_workflow, "generate_structured", lambda **_: payload)

    result = p1_workflow.fact_extraction(_case(), "脱敏材料")

    assert [item["content"] for item in result["key_facts"]] == [
        "甲方与乙方签订施工合同并支付首期款。",
        "乙方进场施工。",
    ]
    assert result["pending_facts"] == ["核验合同原件"]


def test_issue_output_is_legal_question_and_rejects_unknown_fact_ids(monkeypatch):
    facts = [
        models.CaseFact(id=11, ai_fact="甲方与乙方签订施工合同。", status="已确认"),
        models.CaseFact(id=12, ai_fact="乙方未按期完成施工。", status="已确认"),
    ]
    payload = {
        "issues": [
            {
                "title": "乙方是否构成违约",
                "description": "需判断合同义务和履行期限。",
                "analysis_hint": "核验构成要件。",
                "issue_type": "一般法律争点",
                "elements": ["合同义务", "履行期限"],
                "burden_of_proof": ["主张权利的一方证明违约事实"],
                "importance": "高",
                "related_fact_ids": ["11", "12"],
            },
            {
                "title": "乙方是否构成违约？",
                "description": "重复问题",
                "analysis_hint": "核验构成要件。",
                "issue_type": "一般法律争点",
                "elements": ["合同义务"],
                "burden_of_proof": ["主张权利的一方证明违约事实"],
                "importance": "高",
                "related_fact_ids": ["11"],
            },
        ]
    }
    monkeypatch.setattr(p1_workflow, "generate_structured", lambda **_: payload)

    result = p1_workflow.issue_identification(_case(), facts)

    assert len(result["issues"]) == 1
    issue = result["issues"][0]
    assert issue["title"] == "乙方是否构成违约？"
    assert issue["related_fact_ids"] == ["11", "12"]
    assert "待裁判的法律问题" in issue["description"]
    assert "构成要件" in issue["analysis_hint"]


def test_issue_fallback_uses_single_question_per_issue():
    facts = [
        models.CaseFact(id=1, ai_fact="双方签订合同并约定付款期限。", status="已确认"),
        models.CaseFact(id=2, ai_fact="乙方未按期付款。", status="已确认"),
    ]

    result = p1_workflow._fallback_issues(facts)

    assert result["issues"]
    assert all(item["title"].endswith("？") for item in result["issues"])
    assert all(item["related_fact_ids"] for item in result["issues"])
    assert all("待裁判的法律问题" in item["description"] for item in result["issues"])


def test_issue_generation_fails_when_no_candidate_references_a_known_fact(monkeypatch):
    facts = [models.CaseFact(id=1, ai_fact="双方签订合同。", status="已确认")]
    monkeypatch.setattr(
        p1_workflow,
        "generate_structured",
        lambda **_: {
            "issues": [
                {
                    "title": "是否构成违约",
                    "description": "需要判断",
                    "analysis_hint": "核验构成要件",
                    "importance": "高",
                    "issue_type": "一般法律争点",
                    "elements": ["合同义务"],
                    "burden_of_proof": ["主张权利的一方证明违约事实"],
                    "related_fact_ids": ["999"],
                }
            ],
        },
    )

    with pytest.raises(p1_workflow.StructuredOutputError) as exc_info:
        p1_workflow.issue_identification(_case(), facts)

    assert exc_info.value.code == "issue_quality_validation_failed"


def test_fact_rerun_discards_only_untouched_drafts(db: Session):
    case = _case()
    case.fact_version = 2
    db.add(case)
    db.flush()
    unit = models.WorkUnit(case_id=case.id, code="fact_extraction", title="事实提取", sequence=1)
    db.add(unit)
    db.flush()
    untouched = models.CaseFact(
        case_id=case.id, work_unit_id=unit.id, ai_fact="旧 AI 草稿", status="待确认", fact_version=2
    )
    edited = models.CaseFact(
        case_id=case.id,
        work_unit_id=unit.id,
        ai_fact="AI 原文",
        human_fact="律师修订",
        status="已确认",
        fact_version=2,
    )
    rejected = models.CaseFact(
        case_id=case.id, work_unit_id=unit.id, ai_fact="已驳回事实", status="已驳回", fact_version=2
    )
    db.add_all([untouched, edited, rejected])
    db.commit()

    discard_unreviewed_fact_drafts(db, case, unit)

    remaining = db.query(models.CaseFact).filter_by(case_id=case.id).all()
    assert {item.ai_fact for item in remaining} == {"AI 原文", "已驳回事实"}


def test_issue_rerun_preserves_human_touched_suggestions(db: Session):
    case = _case()
    case.issue_version = 3
    db.add(case)
    db.flush()
    unit = models.WorkUnit(
        case_id=case.id, code="issue_identification", title="争点识别", sequence=2
    )
    db.add(unit)
    db.flush()
    untouched = models.CaseIssue(
        case_id=case.id, work_unit_id=unit.id, title="旧建议", status="AI建议", issue_version=3
    )
    modified = models.CaseIssue(
        case_id=case.id,
        work_unit_id=unit.id,
        title="律师修改建议",
        status="AI建议",
        issue_version=3,
    )
    confirmed = models.CaseIssue(
        case_id=case.id,
        work_unit_id=unit.id,
        title="已确认争点",
        status="人工确认",
        issue_version=3,
    )
    db.add_all([untouched, modified, confirmed])
    db.flush()
    db.add(
        models.DecisionTrace(
            case_id=case.id,
            work_unit_id=unit.id,
            action="修改",
            object_type="争点",
            object_id=modified.id,
            ai_suggestion="旧标题",
            human_revision=modified.title,
            revision_reason="律师修订",
        )
    )
    db.commit()

    discard_unreviewed_issue_suggestions(db, case, unit)

    remaining = db.query(models.CaseIssue).filter_by(case_id=case.id).all()
    assert {item.title for item in remaining} == {"律师修改建议", "已确认争点"}
