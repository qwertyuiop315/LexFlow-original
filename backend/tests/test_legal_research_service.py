from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_research.errors import (
    MCP_NO_RESULTS,
    NO_SELECTED_SOURCE,
    QUERY_NOT_CONFIRMED,
    LegalResearchError,
)
from app.services.legal_research.service import LegalResearchService, analysis_research_is_stale
from app.utils import to_json
from tests.legal_research_helpers import add_research_case, confirm_support_plans, publish_research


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


def test_query_must_be_confirmed_and_amount_survives_hash_round_trip(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case,
        effective_at=date(2025, 3, 12),
        reason="生成",
        operation_id="amount:generate",
    )
    db.flush()
    query = service._latest_queries(run.id).popitem()[1]
    confirm_support_plans(service, case, run, operation_prefix="amount")
    original_hash = query.query_hash

    with pytest.raises(LegalResearchError) as error:
        service.run_query(case, query.id, operation_id="amount:run:early")
    assert error.value.code == QUERY_NOT_CONFIRMED

    assert service.serialize_query(query)["necessary_amounts"] == ["500万元"]
    service.confirm_query(case, query.id, reason="确认", operation_id="amount:confirm")
    assert query.query_hash == original_hash
    service.run_query(case, query.id, operation_id="amount:run")
    assert query.status == "executed"
    assert {item.source.provider for item in query.citations} == {"FAKE_MCP"}


def test_empty_provider_result_has_distinct_no_results_error(db: Session) -> None:
    class EmptyProvider:
        provider_name = "EMPTY_TEST_PROVIDER"

        def search_laws(self, _request):
            return []

    case, _ = add_research_case(db)
    service = LegalResearchService(db, client=EmptyProvider())  # type: ignore[arg-type]
    run = service.generate_queries(
        case,
        effective_at=None,
        reason="生成",
        operation_id="empty:generate",
    )
    query = service._latest_queries(run.id).popitem()[1]
    confirm_support_plans(service, case, run, operation_prefix="empty")
    service.confirm_query(
        case,
        query.id,
        reason="确认",
        operation_id="empty:confirm",
    )

    with pytest.raises(LegalResearchError) as caught:
        service.run_query(case, query.id, operation_id="empty:run")

    assert caught.value.code == MCP_NO_RESULTS
    assert caught.value.status_code == 404
    assert query.status == "failed"


def test_publish_requires_adopted_source_and_is_idempotent_per_case(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(case, effective_at=None, reason="生成", operation_id="shared-op")
    confirm_support_plans(service, case, run, operation_prefix="publish-check")
    for query in service._latest_queries(run.id).values():
        service.confirm_query(case, query.id, reason="确认", operation_id=f"confirm:{query.id}")
        service.run_query(case, query.id, operation_id=f"run:{query.id}")
        for citation in query.citations:
            if citation.source.validation_status == "INVALID":
                service.select_citation(
                    case,
                    citation.id,
                    selection_status="rejected",
                    reason="明确拒绝无效来源",
                    selected_excerpt=None,
                    acknowledge_warning=False,
                    operation_id=f"reject:{citation.id}",
                )

    # 律师未采用任何来源时仍必须失败关闭，不能发布空草稿。
    with pytest.raises(LegalResearchError) as error:
        service.publish_run(case, run.id, reason="过早发布", operation_id="publish:early")
    assert error.value.code == NO_SELECTED_SOURCE

    other_case, _ = add_research_case(db, title="另一虚构案件")
    other_run = service.generate_queries(
        other_case, effective_at=None, reason="生成", operation_id="shared-op"
    )
    assert other_run.case_id == other_case.id
    assert other_run.id != run.id


def test_publish_uses_adopted_allowlist_and_ignores_pending_invalid_sources(db: Session) -> None:
    case, issue = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="allowlist:generate"
    )
    confirm_support_plans(service, case, run, operation_prefix="allowlist")
    valid = None
    valid_ids = []
    invalid = []
    for query in service._latest_queries(run.id).values():
        service.confirm_query(
            case, query.id, reason="确认", operation_id=f"allowlist:confirm:{query.id}"
        )
        service.run_query(case, query.id, operation_id=f"allowlist:run:{query.id}")
        query_valid = next(
            item for item in query.citations if item.source.validation_status == "VALID"
        )
        invalid.extend(
            item for item in query.citations if item.source.validation_status == "INVALID"
        )
        service.select_citation(
            case,
            query_valid.id,
            selection_status="adopted",
            reason="采用有效来源",
            selected_excerpt=None,
            acknowledge_warning=False,
            operation_id=f"allowlist:adopt:{query_valid.id}",
        )
        valid = valid or query_valid
        valid_ids.append(query_valid.id)
    assert valid is not None
    assert invalid
    assert all(item.selection_status == "pending" for item in invalid)

    published, replayed = service.publish_run(
        case,
        run.id,
        reason="仅发布已采用来源",
        operation_id="allowlist:publish",
    )

    assert replayed is False
    assert published.status == "published"
    assert all(item.selection_status == "pending" for item in invalid)
    context_run, contexts = service.analysis_context(case, issue.id)
    assert context_run.id == run.id
    assert [item.citation_id for item in contexts] == valid_ids


def test_published_research_binds_analysis_and_citation_revocation_stales_it(db: Session) -> None:
    case, issue = add_research_case(db)
    run, query, citation = publish_research(db, case)
    service = LegalResearchService(db)
    context_run, contexts = service.analysis_context(case, issue.id)
    assert context_run.id == run.id
    assert citation.id in [item.citation_id for item in contexts]
    assert {item.support_slot_id for item in contexts}

    output = models.AIOutput(
        case_id=case.id,
        output_type="legal_analysis",
        title="虚构分析",
        content="只使用 adopted citation 的分析",
        input_snapshot_json=to_json(
            {
                "legal_research_run_id": run.id,
                "legal_research_published_version": run.published_version,
                "legal_research_digest": run.query_set_digest,
                "citation_ids": [citation.id],
                "source_content_hashes": {
                    str(citation.source_record_id): citation.source.content_hash
                },
            }
        ),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
    )
    db.add(output)
    db.flush()
    assert analysis_research_is_stale(db, output, case) is False

    service.select_citation(
        case,
        citation.id,
        selection_status="rejected",
        reason="撤销采用",
        selected_excerpt=None,
        acknowledge_warning=False,
        operation_id="research:revoke",
    )
    assert run.status == "stale"
    assert analysis_research_is_stale(db, output, case) is True


def test_material_fact_or_issue_version_change_stales_published_run(db: Session) -> None:
    case, _ = add_research_case(db)
    run, _, _ = publish_research(db, case, operation_prefix="lineage")
    case.fact_version += 1
    assert LegalResearchService(db).run_stale_reason(case, run) == "fact_version_changed"
