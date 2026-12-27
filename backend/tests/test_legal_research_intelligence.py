from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_research.errors import (
    NO_SELECTED_SOURCE,
    SUPPORT_PLAN_NOT_CONFIRMED,
    LegalResearchError,
)
from app.services.legal_research.providers.fake import FakeLegalResearchProvider
from app.services.legal_research.service import LegalResearchService
from tests.legal_research_helpers import add_research_case, confirm_support_plans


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


def test_support_plan_creates_multiple_slot_queries_and_blocks_early_confirmation(
    db: Session,
) -> None:
    case, issue = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="intelligence:generate"
    )

    assert len(run.support_plans) == 1
    plan = run.support_plans[0]
    assert plan.issue_id == issue.id
    assert plan.review_status == "pending"
    assert len(plan.slots) >= 2
    queries = service._latest_queries_by_issue(run.id)[issue.id]
    assert {query.support_slot_id for query in queries} == {slot.id for slot in plan.slots}

    with pytest.raises(LegalResearchError) as caught:
        service.confirm_query(
            case, queries[0].id, reason="过早确认", operation_id="intelligence:early"
        )
    assert caught.value.code == SUPPORT_PLAN_NOT_CONFIRMED


def test_publish_still_fails_closed_when_nothing_selected(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="coverage:generate"
    )
    confirm_support_plans(service, case, run, operation_prefix="coverage")

    for query in service._latest_queries(run.id).values():
        service.confirm_query(
            case, query.id, reason="确认", operation_id=f"coverage:confirm:{query.id}"
        )
        service.run_query(case, query.id, operation_id=f"coverage:run:{query.id}")

    with pytest.raises(LegalResearchError) as caught:
        service.publish_run(case, run.id, reason="尚未采用", operation_id="coverage:publish")
    assert caught.value.code == NO_SELECTED_SOURCE


def test_publish_with_partial_slot_coverage_records_uncovered_slots(db: Session) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="partial:generate"
    )
    confirm_support_plans(service, case, run, operation_prefix="partial")

    queries = list(service._latest_queries(run.id).values())
    adopted_any = False
    for query in queries:
        service.confirm_query(
            case, query.id, reason="确认", operation_id=f"partial:confirm:{query.id}"
        )
        service.run_query(case, query.id, operation_id=f"partial:run:{query.id}")
        for citation in query.citations:
            if citation.source.validation_status == "VALID" and not adopted_any:
                service.select_citation(
                    case,
                    citation.id,
                    selection_status="adopted",
                    reason="仅采用一条推荐来源",
                    selected_excerpt=None,
                    acknowledge_warning=False,
                    operation_id=f"partial:adopt:{citation.id}",
                )
                adopted_any = True
            elif citation.source.validation_status == "INVALID":
                service.select_citation(
                    case,
                    citation.id,
                    selection_status="rejected",
                    reason="拒绝无效来源",
                    selected_excerpt=None,
                    acknowledge_warning=False,
                    operation_id=f"partial:reject:{citation.id}",
                )
    assert adopted_any is True

    published, replayed = service.publish_run(
        case,
        run.id,
        reason="发布局部覆盖法律研究",
        operation_id="partial:publish",
    )
    assert replayed is False
    assert published.status == "published"

    event = (
        db.query(models.WorkflowEvent)
        .filter_by(
            case_id=case.id,
            event_type="LEGAL_RESEARCH_VERSION_PUBLISHED",
        )
        .order_by(models.WorkflowEvent.id.desc())
        .first()
    )
    assert event is not None
    payload = json.loads(event.payload_json)
    assert payload.get("partial_coverage") is True
    assert payload.get("uncovered_required_slot_ids") or payload.get("citation_ids")


class _RankingGateway:
    def generate(self, *, messages, task_type, json_schema, prompt_version, skill_name):
        assert task_type == "legal_source_recommendation"
        assert prompt_version == "legal-source-ranking.v1"
        assert skill_name == "Legal Research Recommendation Skill"
        raw = messages[-1]["content"]
        payload = json.loads(raw[raw.index("{") :])
        recommendations = []
        for index, candidate in enumerate(payload["citations"], start=1):
            invalid = candidate["validation_status"] == "INVALID"
            recommendations.append(
                {
                    "citation_id": candidate["citation_id"],
                    "rank": index,
                    "relevance": "not_relevant" if invalid else "direct",
                    "reasoning": "仅根据当前支撑槽位和 MCP 返回正文判断。",
                    "support_direction": "neutral",
                    "limitations": "仍需律师核验效力与案件时点。",
                    "related_fact_ids": [],
                }
            )
        return json.dumps({"recommendations": recommendations}, ensure_ascii=False), {
            "provider": "test-llm",
            "model": "test-model",
            "latency_ms": 1,
        }


class _RepairingRankingGateway:
    def __init__(self):
        self.calls = 0

    def generate(self, *, messages, task_type, json_schema, prompt_version, skill_name):
        self.calls += 1
        raw = messages[1]["content"]
        payload = json.loads(raw[raw.index("{") :])
        candidates = payload["citations"]
        if self.calls == 1:
            recommendations = []
        else:
            recommendations = [
                {
                    "citation_id": item["citation_id"],
                    "rank": index + 1,
                    "relevance": "not_relevant"
                    if item["validation_status"] == "INVALID"
                    else "direct",
                    "reasoning": "修复后仅针对当前 MCP 候选排序。",
                    "support_direction": "neutral",
                    "limitations": "仍需律师核验。",
                    "related_fact_ids": [],
                }
                for index, item in enumerate(candidates)
            ]
        return json.dumps({"recommendations": recommendations}, ensure_ascii=False), {
            "provider": "test-llm",
            "model": "test-model",
            "latency_ms": 1,
        }


class _ExpandingLegalProvider(FakeLegalResearchProvider):
    def __init__(self):
        super().__init__()
        self.calls = 0

    def search_laws(self, request):
        self.calls += 1
        records = super().search_laws(request)
        return records[:1] if self.calls == 1 else records


def test_source_ranking_is_query_scoped_and_never_changes_lawyer_selection(db: Session) -> None:
    case, issue = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="rank:generate"
    )
    confirm_support_plans(service, case, run, operation_prefix="rank")
    query = service._latest_queries_by_issue(run.id)[issue.id][0]
    service.confirm_query(case, query.id, reason="确认", operation_id="rank:confirm")
    service.run_query(case, query.id, operation_id="rank:run")
    assert all(item.selection_status == "pending" for item in query.citations)

    service._intelligence_provider = _RankingGateway()
    ranked = service.rank_query_sources(case, query.id, operation_id="rank:llm")

    assert ranked.ranking_status == "completed"
    assert {item.ai_rank for item in ranked.citations} == set(range(1, len(ranked.citations) + 1))
    assert all(item.ai_reasoning for item in ranked.citations)
    assert all(item.selection_status == "pending" for item in ranked.citations)
    assert all(
        item.ai_relevance == "not_relevant"
        for item in ranked.citations
        if item.source.validation_status == "INVALID"
    )


def test_source_ranking_repairs_one_invalid_structured_response(db: Session) -> None:
    case, issue = add_research_case(db)
    service = LegalResearchService(db)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="rank-repair:generate"
    )
    confirm_support_plans(service, case, run, operation_prefix="rank-repair")
    query = service._latest_queries_by_issue(run.id)[issue.id][0]
    service.confirm_query(case, query.id, reason="确认", operation_id="rank-repair:confirm")
    service.run_query(case, query.id, operation_id="rank-repair:run")
    gateway = _RepairingRankingGateway()
    service._intelligence_provider = gateway

    ranked = service.rank_query_sources(case, query.id, operation_id="rank-repair:llm")

    assert gateway.calls == 2
    assert ranked.ranking_status == "completed"
    assert all(item.selection_status == "pending" for item in ranked.citations)


def test_recommendation_draft_automates_search_but_waits_for_consolidated_lawyer_confirmation(
    db: Session,
) -> None:
    case, _ = add_research_case(db)
    service = LegalResearchService(db)

    run = service.prepare_recommendation_draft(
        case,
        reason="自动准备法规推荐草稿",
        operation_id="recommendation-draft:prepare",
    )
    queries = list(service._latest_queries(run.id).values())

    assert queries
    assert all(query.status == "executed" for query in queries)
    assert all(query.ranking_status in {"completed", "deterministic"} for query in queries)
    assert all(plan.review_status == "pending" for plan in run.support_plans)
    assert all(
        citation.selection_status == "pending" for query in queries for citation in query.citations
    )

    selected_ids = []
    for query in queries:
        selected = next(
            item for item in query.citations if item.source.validation_status == "VALID"
        )
        selected_ids.append(selected.id)
    published, replayed = service.confirm_recommendation_draft(
        case,
        run.id,
        adopted_citation_ids=selected_ids,
        acknowledge_warning_citation_ids=[],
        reason="律师集中确认 AI 法规推荐草稿",
        operation_id="recommendation-draft:confirm",
    )

    assert replayed is False
    assert published.status == "published"
    assert all(
        plan.review_status in {"confirmed", "modified"}
        for plan in run.support_plans
        if plan.review_status != "stale"
    )
    assert {
        item.id
        for query in queries
        for item in query.citations
        if item.selection_status == "adopted"
    } == set(selected_ids)


def test_rerun_flushes_new_citations_before_ranking_with_existing_results(db: Session) -> None:
    case, _ = add_research_case(db)
    provider = _ExpandingLegalProvider()
    service = LegalResearchService(db, client=provider, intelligence_provider=None)
    run = service.generate_queries(
        case, effective_at=None, reason="生成", operation_id="expanding:generate"
    )
    confirm_support_plans(service, case, run, operation_prefix="expanding")
    query = next(iter(service._latest_queries(run.id).values()))
    service.confirm_query(case, query.id, reason="确认", operation_id="expanding:confirm")
    service.run_query(case, query.id, operation_id="expanding:first")
    assert len(query.citations) == 1

    query.status = "confirmed"
    service.run_query(case, query.id, operation_id="expanding:second")

    assert len(query.citations) > 1
    assert all(item.id is not None for item in query.citations)
    assert all(item.ai_rank is not None for item in query.citations)
