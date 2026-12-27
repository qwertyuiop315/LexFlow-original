from __future__ import annotations

import socket

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.case_retrieval.service import CaseRetrievalService
from app.services.legal_research.service import LegalResearchService
from app.utils import from_json
from scripts.seed_showcase import (
    SHOWCASE_CASES,
    ShowcaseSeedError,
    seed_showcase_dataset,
)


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


def forbid_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*_args, **_kwargs):
        raise AssertionError("showcase seed attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", no_network)


def test_showcase_seed_builds_complete_fake_lineage_without_network(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEXFLOW_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    forbid_network(monkeypatch)

    [case_id] = seed_showcase_dataset(db, fixtures=SHOWCASE_CASES[:1])
    case = db.get(models.Case, case_id)
    assert case is not None
    assert not any(
        marker in f"{case.title} {case.case_no}" for marker in ("演示", "模拟", "路演", "ROADSHOW")
    )
    assert (
        case.material_version,
        case.fact_version,
        case.issue_version,
        case.analysis_version,
        case.report_version,
    ) == (1, 1, 1, 1, 1)
    assert case.status == "completed"
    assert len(case.facts) == 4
    assert len(case.issues) == 2
    assert len(case.evidences) == 3

    research = LegalResearchService(db).get_workspace(case)
    assert research["current_published_run"]["status"] == "published"
    adopted_laws = (
        db.query(models.IssueLegalCitation)
        .filter_by(
            case_id=case.id,
            selection_status="adopted",
        )
        .all()
    )
    assert adopted_laws
    assert {item.source.provider for item in adopted_laws} == {"FAKE_MCP"}
    assert all("模拟" not in item.source.title for item in adopted_laws)

    retrieval = CaseRetrievalService(db).get_workspace(case)
    assert retrieval["current_published_run"]["status"] == "published"
    adopted_cases = (
        db.query(models.IssueCaseCitation)
        .filter_by(
            case_id=case.id,
            selection_status="adopted",
        )
        .all()
    )
    assert adopted_cases
    assert {item.source.provider for item in adopted_cases} == {"FAKE_CASE_PROVIDER"}
    assert all(
        "演示" not in f"{item.source.case_name} {item.source.case_number}" for item in adopted_cases
    )

    comparison = (
        db.query(models.AIOutput)
        .filter_by(
            case_id=case.id,
            output_type="case_comparison",
        )
        .one()
    )
    assert from_json(comparison.meta_json, {})["provider"] == "FAKE_CASE_AI"
    analyses = (
        db.query(models.AIOutput)
        .filter_by(
            case_id=case.id,
            output_type="legal_analysis",
        )
        .all()
    )
    assert len(analyses) == len(case.issues)
    assert {item.review_status for item in analyses} == {"已接受"}
    report = (
        db.query(models.AIOutput)
        .filter_by(
            case_id=case.id,
            output_type="legal_report",
        )
        .one()
    )
    assert report.review_status == "已接受"
    assert report.report_version == 1
    assert from_json(report.meta_json, {})["document_quality"]["score"] == 100


def test_showcase_seed_is_idempotent(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEXFLOW_ENV", "development")
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    first_ids = seed_showcase_dataset(db, fixtures=SHOWCASE_CASES[:1])
    before = (
        db.query(models.Case).count(),
        db.query(models.AIOutput).count(),
        db.query(models.WorkflowEvent).count(),
        db.query(models.LegalSourceRecord).count(),
        db.query(models.JudicialCaseRecord).count(),
    )
    second_ids = seed_showcase_dataset(db, fixtures=SHOWCASE_CASES[:1])
    after = (
        db.query(models.Case).count(),
        db.query(models.AIOutput).count(),
        db.query(models.WorkflowEvent).count(),
        db.query(models.LegalSourceRecord).count(),
        db.query(models.JudicialCaseRecord).count(),
    )
    assert second_ids == first_ids
    assert after == before

    reset_ids = seed_showcase_dataset(
        db,
        fixtures=SHOWCASE_CASES[:1],
        reset=True,
    )
    assert db.query(models.Case).count() == 1
    assert db.query(models.Case).filter_by(id=reset_ids[0], report_version=1).one()
    assert db.query(models.LegalMemory).filter_by(category="办案方法").count() == 1


def test_showcase_seed_rejects_production(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEXFLOW_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", "postgresql://production.invalid/lexflow")
    with pytest.raises(ShowcaseSeedError, match="不得写入生产"):
        seed_showcase_dataset(db, fixtures=SHOWCASE_CASES[:1])
    assert db.query(models.Case).count() == 0
