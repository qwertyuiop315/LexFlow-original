from __future__ import annotations

import json
import socket

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.analyses import generation as analysis_generation
from app.services.legal_research import LegalResearchService
from app.services.legal_research.service import analysis_research_is_stale
from app.services.workflow.stale import analysis_is_stale, report_is_stale
from scripts.seed_legal_research_acceptance import (
    AcceptanceSeedError,
    seed_legal_research_acceptance,
)
from tests.legal_research_helpers import add_research_case


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def add_second_issue(db: Session, case: models.Case) -> models.CaseIssue:
    issue = models.CaseIssue(
        case_id=case.id,
        title="工程质量责任是否成立",
        description="虚构测试争点",
        status="人工确认",
        fact_version=case.fact_version,
        issue_version=case.issue_version,
    )
    db.add(issue)
    db.commit()
    return issue


def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*_args, **_kwargs):
        raise AssertionError("acceptance seed attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)


def test_seed_dry_run_uses_fake_provider_without_persisting_or_logging_content(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    case, _ = add_research_case(db)
    add_second_issue(db, case)
    forbid_network(monkeypatch)

    result = seed_legal_research_acceptance(
        db,
        case.id,
        dry_run=True,
        app_env="test",
    )

    assert result.dry_run is True
    assert len(result.queries) >= 4
    assert db.query(models.LegalResearchRun).filter_by(case_id=case.id).count() == 0
    assert db.query(models.LegalSourceRecord).filter_by(case_id=case.id).count() == 0
    logged = "\n".join(record.getMessage() for record in caplog.records)
    assert case.raw_facts not in logged
    assert "本虚构条文仅用于测试" not in logged


def test_seed_rejects_production_before_writing(db: Session) -> None:
    case, _ = add_research_case(db)

    with pytest.raises(AcceptanceSeedError, match="仅允许"):
        seed_legal_research_acceptance(db, case.id, app_env="production")

    assert db.query(models.LegalResearchRun).filter_by(case_id=case.id).count() == 0


def test_seed_is_idempotent_covers_every_issue_and_unlocks_analysis(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, first_issue = add_research_case(db)
    second_issue = add_second_issue(db, case)
    forbid_network(monkeypatch)

    result = seed_legal_research_acceptance(db, case.id, app_env="test")
    assert result.published_version == 1
    assert {row["issue_id"] for row in result.queries} == {first_issue.id, second_issue.id}

    run = db.get(models.LegalResearchRun, result.run_id)
    assert run is not None
    latest = LegalResearchService(db)._latest_queries(run.id)
    grouped = LegalResearchService(db)._latest_queries_by_issue(run.id)
    assert set(grouped) == {first_issue.id, second_issue.id}
    for query in latest.values():
        adopted = [item for item in query.citations if item.selection_status == "adopted"]
        assert adopted
        assert {item.source.validation_status for item in adopted} == {"VALID"}
        assert all(
            item.selection_status == "rejected"
            for item in query.citations
            if item.source.validation_status == "INVALID"
        )

    with pytest.raises(AcceptanceSeedError, match="已有当前有效 published"):
        seed_legal_research_acceptance(db, case.id, app_env="test")
    assert db.query(models.LegalResearchRun).filter_by(case_id=case.id).count() == 1

    unit = models.WorkUnit(
        case_id=case.id,
        code=f"legal_analysis:{first_issue.id}",
        title="虚构分析",
        sequence=4,
        status="待处理",
        parent_issue_id=first_issue.id,
    )
    db.add(unit)
    db.commit()
    monkeypatch.setattr(
        analysis_generation,
        "legal_analysis",
        lambda *_args: {
            "core_conclusion": "虚构结论",
            "risk_level": "中",
            "main_reasons": ["虚构理由"],
            "legal_directions": ["模型分析方向"],
            "counter_arguments": [],
            "uncertainties": [],
            "evidence_needs": [],
            "next_actions": [],
            "confidence": "中",
        },
    )
    analysis_generation.run_ai_legal_analysis(db, case, unit)
    analysis = db.get(models.AIOutput, unit.ai_output_id)
    assert analysis is not None
    assert analysis_research_is_stale(db, analysis, case) is False

    report = models.AIOutput(
        case_id=case.id,
        output_type="legal_report",
        title="虚构报告",
        content="虚构报告内容",
        review_status="已接受",
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=json.dumps({"analysis_ids": [analysis.id]}),
    )
    db.add(report)
    db.flush()

    case.fact_version += 1
    LegalResearchService(db).mark_stale(case.id, "fact_version_changed")
    db.flush()
    assert run.status == "stale"
    assert analysis_research_is_stale(db, analysis, case) is True
    assert analysis_is_stale(analysis, case, db) is True
    assert report_is_stale(report, case, {analysis.id}) is True
