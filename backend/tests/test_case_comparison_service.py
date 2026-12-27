from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.case_comparison.errors import COMPARISON_VALIDATION_FAILED, CaseComparisonError
from app.services.case_comparison.prompts import DISCLAIMER
from app.services.case_comparison.service import CaseComparisonService
from app.services.case_retrieval.service import CaseRetrievalService
from tests.test_case_retrieval_service import _ready_case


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


def _published_retrieval(db: Session, suffix: str = "a"):
    case, issue = _ready_case(db, title=f"虚构类案比较案件 {suffix}")
    retrieval = CaseRetrievalService(db)
    run = retrieval.generate_queries(
        case, reason="生成", operation_id=f"comparison-fixture:{suffix}:generate"
    )
    query = run.queries[0]
    retrieval.confirm_query(
        case, query.id, reason="确认", operation_id=f"comparison-fixture:{suffix}:confirm"
    )
    retrieval.run_query(case, query.id, operation_id=f"comparison-fixture:{suffix}:run")
    retrieval.decide_citation(
        case,
        query.citations[0].id,
        selection_status="adopted",
        legal_treatment="supporting",
        reason="采用虚构类案",
        operation_id=f"comparison-fixture:{suffix}:adopt",
    )
    retrieval.decide_citation(
        case,
        query.citations[1].id,
        selection_status="rejected",
        legal_treatment="distinguished",
        reason="事实差异",
        operation_id=f"comparison-fixture:{suffix}:reject",
    )
    retrieval.publish_run(
        case, run.id, reason="发布", operation_id=f"comparison-fixture:{suffix}:publish"
    )
    return case, issue, run


def test_adopted_case_enters_comparison_and_snapshot_is_bound(db: Session) -> None:
    case, issue, run = _published_retrieval(db)
    output = CaseComparisonService(db).generate_comparison(
        case, reason="生成比较", operation_id="comparison:generate"
    )
    assert output.output_type == "case_comparison"
    snapshot = json.loads(output.input_snapshot_json)
    assert snapshot["retrieval_run_id"] == run.id
    assert snapshot["retrieval_version"] == run.published_version
    assert snapshot["retrieval_digest"] == run.retrieval_digest
    assert snapshot["issue_ids"] == [issue.id]
    assert len(snapshot["citation_ids"]) == 1
    assert len(snapshot["source_record_ids"]) == 1
    assert snapshot["content_hash"]
    assert snapshot["validation_status"]
    body = json.loads(output.content)
    assert body["disclaimer"] == DISCLAIMER
    assert len(body["items"]) == 1
    assert body["items"][0]["legal_value"] == "supporting"
    assert CaseComparisonService(db).output_stale_reason(case, output) is None

    citation = db.query(models.IssueCaseCitation).filter_by(id=snapshot["citation_ids"][0]).one()
    citation.source.content_hash = "f" * 64
    assert (
        CaseComparisonService(db).output_stale_reason(case, output) == "source_content_hash_changed"
    )


@pytest.mark.parametrize("selection_status", ["pending", "rejected"])
def test_pending_or_rejected_citations_do_not_enter_comparison(
    db: Session, selection_status: str
) -> None:
    case, issue, run = _published_retrieval(db)
    citation = (
        db.query(models.IssueCaseCitation)
        .filter_by(case_id=case.id, selection_status="adopted")
        .one()
    )
    citation.selection_status = selection_status
    run.status = "stale"
    run.stale_reason = "citation_selection_changed"
    with pytest.raises(CaseComparisonError):
        CaseComparisonService(db).generate_comparison(
            case, reason="不应生成", operation_id="comparison:blocked"
        )


def test_stale_retrieval_blocks_comparison_and_cross_case_isolation(db: Session) -> None:
    case_a, _, run_a = _published_retrieval(db, "a")
    case_b, _, _ = _published_retrieval(db, "b")
    run_a.status = "stale"
    run_a.stale_reason = "fact_version_changed"
    with pytest.raises(CaseComparisonError):
        CaseComparisonService(db).generate_comparison(case_a, operation_id="comparison:stale")
    assert not CaseRetrievalService(db).comparison_context(case_a)
    with pytest.raises(CaseComparisonError):
        CaseComparisonService(db).generate_comparison(
            case_b, issue_ids=[999999], operation_id="comparison:foreign"
        )


def test_validator_rejects_modified_case_metadata_and_unknown_citation(db: Session) -> None:
    case, _, _ = _published_retrieval(db)
    service = CaseComparisonService(db)
    context = CaseRetrievalService(db).comparison_context(case)
    bad = service._fake_ai_response(context)
    bad["items"][0]["case_number"] = "（虚构）民终字第999号"
    with pytest.raises(CaseComparisonError) as error:
        service.ai_generator = lambda _context: bad
        service.generate_comparison(case, operation_id="comparison:bad-metadata")
    assert error.value.code == COMPARISON_VALIDATION_FAILED

    bad_reference = service._fake_ai_response(context)
    bad_reference["items"][0]["citation_id"] = 999999
    with pytest.raises(CaseComparisonError) as error:
        service.ai_generator = lambda _context: bad_reference
        service.generate_comparison(case, operation_id="comparison:bad-reference")
    assert error.value.code == COMPARISON_VALIDATION_FAILED


@pytest.mark.parametrize("model_output", ["不是 JSON", "[]"])
def test_unusable_model_output_is_reported_as_a_validation_failure(
    db: Session, monkeypatch: pytest.MonkeyPatch, model_output: str
) -> None:
    """模型返回不可用的内容时要给出明确错误码，不能变成未处理的异常。"""

    monkeypatch.setattr(
        "app.services.case_comparison.service.LLMGateway.generate",
        lambda *args, **kwargs: (model_output, {"provider": "test"}),
    )
    with pytest.raises(CaseComparisonError) as error:
        CaseComparisonService(db)._llm_response([])
    assert error.value.code == COMPARISON_VALIDATION_FAILED
    assert error.value.status_code == 502
