from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_research.errors import (
    MCP_NO_RESULTS,
    MCP_TIMEOUT,
    NO_SELECTED_SOURCE,
    QUERY_NOT_CONFIRMED,
    RUN_STALE,
    SUPPORT_PLAN_FAILED,
    LegalResearchError,
)
from app.services.legal_research.service import LegalResearchService, analysis_research_is_stale
from app.utils import from_json, to_json
from tests.legal_research_helpers import (
    FlakyLegalProvider,
    add_research_case,
    confirm_support_plans,
    publish_research,
)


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


def test_one_timeout_keeps_the_other_results_and_only_it_is_retried(db: Session) -> None:
    case, _ = add_research_case(db)
    provider = FlakyLegalProvider(timeouts={1})
    service = LegalResearchService(db, client=provider)

    run = service.prepare_recommendation_draft(case, reason="准备", operation_id="flaky:prepare")

    first, *others = sorted(service._latest_queries(run.id).values(), key=lambda item: item.id)
    assert others
    assert first.status == "failed"
    assert all(item.status == "executed" and item.citations for item in others)
    assert run.status == "awaiting_review"
    assert (run.error_code, run.error_message) == (MCP_TIMEOUT, "法律数据服务响应超时。")

    searched = len(provider.requests)
    retried = service.prepare_recommendation_draft(case, reason="重试", operation_id="flaky:retry")

    assert retried.id == run.id
    assert len(provider.requests) == searched + 1
    assert first.status == "executed"
    assert (run.status, run.error_code, run.error_message) == ("completed", None, None)


def test_failed_search_can_be_run_again_even_if_its_round_was_left_failed(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db, client=FlakyLegalProvider(timeouts={1}))
    run = service.generate_queries(case, effective_at=None, reason="生成", operation_id="again")
    confirm_support_plans(service, case, run, operation_prefix="again")
    query = next(iter(service._latest_queries(run.id).values()))
    service.confirm_query(case, query.id, reason="确认", operation_id="again:confirm")
    with pytest.raises(LegalResearchError):
        service.run_query(case, query.id, operation_id="again:first")
    # 以前一条失败会把整轮记成失败，库里可能还留着这样的轮次。
    run.status = run.phase = "failed"

    service.run_query(case, query.id, operation_id="again:second")

    assert query.status == "executed"
    assert run.status == "awaiting_review"


def test_failed_search_can_be_reworded_and_run_again(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db, client=FlakyLegalProvider(timeouts={1}))
    run = service.prepare_recommendation_draft(case, reason="准备", operation_id="reword:prepare")
    failed = next(q for q in service._latest_queries(run.id).values() if q.status == "failed")
    confirm_support_plans(service, case, run, operation_prefix="reword")

    revised = service.revise_query(
        case,
        failed.id,
        changes={"confirmed_terms": ["工程价款优先受偿"]},
        reason="换一个检索词",
        operation_id="reword:revise",
    )
    service.confirm_query(case, revised.id, reason="确认", operation_id="reword:confirm")
    service.run_query(case, revised.id, operation_id="reword:run")

    assert (failed.status, revised.status) == ("stale", "executed")
    assert (run.status, run.error_code) == ("completed", None)


def test_changing_the_plan_drops_the_search_that_failed(db: Session) -> None:
    case, _ = add_research_case(db)
    provider = FlakyLegalProvider(timeouts={1})
    service = LegalResearchService(db, client=provider)
    run = service.prepare_recommendation_draft(case, reason="准备", operation_id="replan:prepare")
    failed = next(q for q in service._latest_queries(run.id).values() if q.status == "failed")

    service.review_support_plan(
        case,
        run.support_plans[0].id,
        support_requirement=None,
        reason=None,
        slots=[
            {
                "slot_key": "priority_right",
                "type": "claim_basis",
                "title": "优先受偿",
                "question": "工程价款是否享有优先受偿权？",
                "required": True,
            }
        ],
        review_reason="只查优先受偿",
        reviewer="测试律师",
        operation_id="replan:review",
    )

    searched = len(provider.requests)
    service.prepare_recommendation_draft(case, reason="按新计划", operation_id="replan:again")

    assert failed.status == "stale"
    assert [item["issue_title"] for item in provider.requests[searched:]] == [
        "工程价款是否享有优先受偿权？"
    ]


def test_failed_plan_leaves_the_previous_round_alone(db: Session) -> None:
    class DownModel:
        def generate(self, **_kwargs):
            raise RuntimeError("模型服务不可用")

    case, _ = add_research_case(db)
    service = LegalResearchService(db)
    run = service.prepare_recommendation_draft(case, reason="准备", operation_id="plan:first")
    service._intelligence_provider = DownModel()

    with pytest.raises(LegalResearchError) as failed:
        service.prepare_recommendation_draft(
            case, reason="重新准备", operation_id="plan:again", force=True
        )

    assert failed.value.code == SUPPORT_PLAN_FAILED
    # 接口遇到研究错误会提交已写入的内容，所以这时不能已经建了新的一轮、作废了旧的。
    assert db.query(models.LegalResearchRun).filter_by(case_id=case.id).all() == [run]
    assert run.status == "completed"


def test_lawyer_can_publish_without_the_search_that_failed(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db, client=FlakyLegalProvider(timeouts={1}))
    run = service.prepare_recommendation_draft(case, reason="准备", operation_id="partial:prepare")
    queries = service._latest_queries(run.id).values()
    failed = next(item for item in queries if item.status == "failed")
    adopted = [
        next(item.id for item in query.citations if item.source.validation_status == "VALID")
        for query in queries
        if query.status == "executed"
    ]

    service.confirm_recommendation_draft(
        case,
        run.id,
        adopted_citation_ids=adopted,
        acknowledge_warning_citation_ids=[],
        reason="先发布已有依据",
        operation_id="partial:confirm",
    )

    event = (
        db.query(models.WorkflowEvent)
        .filter_by(case_id=case.id, event_type="LEGAL_RESEARCH_VERSION_PUBLISHED")
        .one()
    )
    assert from_json(event.payload_json, {})["uncovered_required_slot_ids"] == [
        failed.support_slot_id
    ]
    # 已发布的版本不能因为补跑一条检索又变回草稿。
    with pytest.raises(LegalResearchError) as refused:
        service.run_query(case, failed.id, operation_id="partial:late")
    assert refused.value.code == RUN_STALE
    assert run.status == "published"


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


def test_adopted_excerpt_changes_stale_the_published_run(db: Session) -> None:
    case, _ = add_research_case(db)
    run, _, citation = publish_research(db, case, operation_prefix="p0-excerpt")
    service = LegalResearchService(db)
    article = citation.source.article_text
    assert len(article) > 4

    def adopt(excerpt, operation):
        service.select_citation(
            case,
            citation.id,
            selection_status="adopted",
            reason="重选摘录",
            selected_excerpt=excerpt,
            acknowledge_warning=False,
            operation_id=operation,
        )

    adopt(None, "p0-unchanged")
    assert run.status == "published"
    assert service.run_stale_reason(case, run) is None
    adopt(article[:3], "p0-changed")
    assert run.status == "stale" and run.stale_reason == "citation_excerpt_changed"


def test_research_digest_binds_the_selected_excerpt(db: Session) -> None:
    case, _ = add_research_case(db)
    run, _, citation = publish_research(db, case, operation_prefix="p0-digest")
    service = LegalResearchService(db)
    assert not citation.selected_excerpt and service.run_stale_reason(case, run) is None
    citation.selected_excerpt = citation.source.article_text[:3]
    assert service.run_stale_reason(case, run) == "research_digest_changed"
