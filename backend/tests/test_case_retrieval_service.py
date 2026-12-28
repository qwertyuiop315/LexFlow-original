from __future__ import annotations

import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.case_retrieval.errors import (
    NO_ADOPTED_CASE,
    PRIVACY_BOUNDARY_VIOLATION,
    PROVIDER_CONFIGURATION_ERROR,
    RETRIEVAL_STALE,
    CaseRetrievalError,
)
from app.services.case_retrieval.privacy import guarded_payload
from app.services.case_retrieval.providers.fake import FakeCaseRetrievalProvider
from app.services.case_retrieval.schemas import CaseSearchRequest
from app.services.case_retrieval.service import CaseRetrievalService
from tests.legal_research_helpers import add_published_research, add_research_case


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


def _ready_case(db: Session, title: str = "虚构类案案件") -> tuple[models.Case, models.CaseIssue]:
    case, issue = add_research_case(db, title=title)
    add_published_research(db, case, issue)
    db.refresh(case)
    db.refresh(issue)
    return case, issue


def test_privacy_guard_rejects_raw_text_and_identifiers() -> None:
    with pytest.raises(CaseRetrievalError) as error:
        guarded_payload(
            CaseSearchRequest(abstract_facts=["raw_facts: 原始材料", "身份证号 310101199001011234"])
        )
    assert error.value.code == PRIVACY_BOUNDARY_VIOLATION


@pytest.mark.parametrize(
    "fact",
    [
        "【自然人_001】电话【手机号_001】。",
        "联系电话 【手机号_001】",
        "联系电话：【手机号_001】、【手机号_002】，双方于2024-01-15签约，欠付1200000元。",
        "手机号码为【手机号_1000】，身份证号码：【身份证号_001】。",
        "银行账号【银行账户_001】，银行卡号：【银行卡_001】。",
    ],
)
def test_privacy_guard_allows_redaction_placeholders(fact: str) -> None:
    assert guarded_payload(CaseSearchRequest(abstract_facts=[fact]))["abstract_facts"] == [fact]


@pytest.mark.parametrize(
    "fact",
    [
        "原告电话13800138000",
        "身份证号 310101199001011234",
        "联系电话：010-88886666",
        "银行账号 6222020200112233445",
        "联系电话 张三处留存",
        "联系电话 【手机号_001】13800138000",
        "13800138000【手机号_001】",
        "联系电话 【手机号_001】，身份证 31010119900101123X",
        "联系电话 【手机号_001】，备用 010-88886666",
        "固话 010-88886666，联系电话 【手机号_001】",
        "联系电话 【手机号_001】（138 0013 8000）",
        "联系电话 【手机号_001】（138****8000）",
        "银行账号【银行账户_001】，另有6222020200112233445",
        "联系电话 【手机号_001】，手机号 一三八零零一三八零零零",
        "联系电话 【手机号_13800138000】",
        "联系电话 【手机号_8888666】",
        "联系电话 【张三_001】",
    ],
)
def test_privacy_guard_blocks_real_identifiers_even_beside_placeholders(fact: str) -> None:
    with pytest.raises(CaseRetrievalError) as error:
        guarded_payload(CaseSearchRequest(abstract_facts=[fact]))
    assert error.value.code == PRIVACY_BOUNDARY_VIOLATION
    assert error.value.status_code == 422


def test_case_with_redacted_phone_completes_retrieval(db: Session) -> None:
    case, issue = _ready_case(db)
    fact = db.query(models.CaseFact).filter_by(case_id=case.id).first()
    fact.human_fact = "【自然人_001】联系电话 【手机号_001】。"
    db.flush()
    add_published_research(db, case, issue)
    service = CaseRetrievalService(db)
    run = service.generate_queries(case, reason="生成", operation_id="redacted-phone:generate")
    query = run.queries[0]
    assert "【手机号_001】" in query.abstract_facts_json
    service.confirm_query(case, query.id, reason="确认", operation_id="redacted-phone:confirm")
    service.run_query(case, query.id, operation_id="redacted-phone:run")
    assert query.status == "executed"
    assert query.result_count > 0


def test_fake_provider_query_revision_and_citation_review_closure(db: Session) -> None:
    case, issue = _ready_case(db)
    service = CaseRetrievalService(db)
    run = service.generate_queries(case, reason="生成类案查询", operation_id="retrieval:generate")
    query = run.queries[0]
    revised = service.revise_query(
        case,
        query.id,
        changes={
            "confirmed_terms": ["工程价款", "结算"],
            "cause_of_action": "建设工程施工合同纠纷",
        },
        reason="补充人工确认术语",
        operation_id="retrieval:revise",
    )
    assert revised.revision == 1
    service.confirm_query(case, revised.id, reason="确认", operation_id="retrieval:confirm")
    revised_again = service.revise_query(
        case,
        revised.id,
        changes={"confirmed_terms": ["工程价款", "结算", "证据"]},
        reason="补充证据术语",
        operation_id="retrieval:revise:confirmed",
    )
    assert revised.status == "stale"
    assert revised_again.revision == 2
    assert revised_again.parent_query_id == revised.id
    service.confirm_query(
        case, revised_again.id, reason="确认修订", operation_id="retrieval:confirm:revised"
    )
    service.run_query(case, revised_again.id, operation_id="retrieval:run")
    assert revised_again.status == "executed"
    assert revised_again.result_count == 2
    assert {citation.source.provider for citation in revised_again.citations} == {
        "FAKE_CASE_PROVIDER"
    }

    first = revised_again.citations[0]
    service.decide_citation(
        case,
        first.id,
        selection_status="adopted",
        legal_treatment="supporting",
        reason="与当前争点高度相关",
        similarity_notes="合同关系和结算争议相似",
        difference_notes="项目背景不同",
        operation_id="retrieval:adopt",
    )
    second = revised_again.citations[1]
    service.decide_citation(
        case,
        second.id,
        selection_status="rejected",
        legal_treatment="distinguished",
        reason="事实差异过大",
        operation_id="retrieval:reject",
    )
    published, replayed = service.publish_run(
        case, run.id, reason="发布类案检索", operation_id="retrieval:publish"
    )
    assert published.status == "published"
    assert published.published_version == 1
    assert replayed is False
    comparison = service.comparison_context(case)
    assert len(comparison) == 1
    assert comparison[0]["citation_id"] == first.id
    assert comparison[0]["source"]["provider"] == "FAKE_CASE_PROVIDER"


def test_rejected_citation_cannot_publish_and_adopted_is_comparison_input(db: Session) -> None:
    case, issue = _ready_case(db)
    service = CaseRetrievalService(db)
    run = service.generate_queries(case, reason="生成", operation_id="comparison:generate")
    query = run.queries[0]
    service.confirm_query(case, query.id, reason="确认", operation_id="comparison:confirm")
    service.run_query(case, query.id, operation_id="comparison:run")
    for citation in query.citations:
        service.decide_citation(
            case,
            citation.id,
            selection_status="rejected",
            legal_treatment="adverse",
            reason="不采用",
            operation_id=f"comparison:reject:{citation.id}",
        )
    # 律师全部拒绝后仍必须失败关闭，不能发布空类案草稿。
    with pytest.raises(CaseRetrievalError) as error:
        service.publish_run(case, run.id, reason="过早发布", operation_id="comparison:publish")
    assert error.value.code == NO_ADOPTED_CASE


def test_case_retrieval_is_case_scoped_and_stales_on_input_change(db: Session) -> None:
    case_a, issue_a = _ready_case(db, "案件 A")
    case_b, issue_b = _ready_case(db, "案件 B")
    service = CaseRetrievalService(db)
    run_a = service.generate_queries(case_a, reason="生成", operation_id="isolation:a:generate")
    query_a = run_a.queries[0]
    service.confirm_query(case_a, query_a.id, reason="确认", operation_id="isolation:a:confirm")
    service.run_query(case_a, query_a.id, operation_id="isolation:a:run")
    assert all(c.case_id == case_a.id for c in query_a.citations)
    with pytest.raises(CaseRetrievalError):
        service.decide_citation(
            case_b,
            query_a.citations[0].id,
            selection_status="adopted",
            legal_treatment="supporting",
            reason="越权",
            operation_id="isolation:b:adopt",
        )

    run_b = service.generate_queries(case_b, reason="生成", operation_id="isolation:b:generate")
    case_a.fact_version += 1
    with pytest.raises(CaseRetrievalError) as error:
        service.confirm_query(case_a, query_a.id, reason="确认", operation_id="isolation:a:stale")
    assert error.value.code == RETRIEVAL_STALE
    assert service.run_stale_reason(case_a, run_a) == "fact_version_changed"
    assert run_b.case_id == case_b.id


def test_fake_case_results_are_only_deterministically_labeled(db: Session) -> None:
    case, _ = _ready_case(db)
    service = CaseRetrievalService(db)
    run = service.generate_queries(case, reason="生成", operation_id="rank-demo:generate")
    query = run.queries[0]
    service.confirm_query(case, query.id, reason="确认", operation_id="rank-demo:confirm")
    service.run_query(case, query.id, operation_id="rank-demo:run")

    ranked = service.rank_query_cases(case, query.id, operation_id="rank-demo:rank")

    assert all(
        item.ranking_model_version == "deterministic-demo-order.v1" for item in ranked.citations
    )
    assert all(
        json.loads(item.ranking_features_json)["execution_mode"] == "deterministic"
        for item in ranked.citations
    )
    assert all(
        "内置类案资料" in json.loads(item.ranking_features_json)["deciding_reason"]
        for item in ranked.citations
    )
    assert all(item.selection_status == "pending" for item in ranked.citations)


def test_fake_case_citations_cannot_be_published_when_demo_cases_are_forbidden(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, _ = _ready_case(db)
    service = CaseRetrievalService(db)
    run = service.generate_queries(case, reason="生成", operation_id="fake-block:generate")
    query = run.queries[0]
    service.confirm_query(case, query.id, reason="确认", operation_id="fake-block:confirm")
    service.run_query(case, query.id, operation_id="fake-block:run")
    citation = query.citations[0]
    service.decide_citation(
        case,
        citation.id,
        selection_status="adopted",
        legal_treatment="supporting",
        reason="仅用于验证生产环境禁止演示类案发布",
        operation_id="fake-block:adopt",
    )

    monkeypatch.setenv("CASE_RETRIEVAL_ALLOW_FAKE", "false")

    with pytest.raises(CaseRetrievalError) as caught:
        service.publish_run(case, run.id, reason="尝试发布", operation_id="fake-block:publish")

    assert caught.value.code == PROVIDER_CONFIGURATION_ERROR
    assert caught.value.details["citation_ids"] == [citation.id]
    assert caught.value.details["required_provider"] == "PKULAW_CASE_MCP"
    assert run.status != "published"


def test_case_recommendation_draft_runs_mcp_and_ranking_before_one_lawyer_confirmation(
    db: Session,
) -> None:
    case, _ = _ready_case(db)
    service = CaseRetrievalService(db)

    run = service.prepare_recommendation_draft(
        case,
        reason="自动准备类案推荐草稿",
        operation_id="case-recommendation:prepare",
    )
    queries = list(service._latest_queries(run.id).values())

    assert queries
    assert all(query.status == "executed" for query in queries)
    assert all(citation.ranking_model_version for query in queries for citation in query.citations)
    assert all(
        citation.selection_status == "pending" for query in queries for citation in query.citations
    )

    selected_ids = [query.citations[0].id for query in queries]
    published, replayed = service.confirm_recommendation_draft(
        case,
        run.id,
        adopted_citation_ids=selected_ids,
        legal_treatments=dict.fromkeys(selected_ids, "supporting"),
        reason="律师集中确认 AI 类案推荐草稿",
        operation_id="case-recommendation:confirm",
    )

    assert replayed is False
    assert published.status == "published"
    assert {
        item.id
        for query in queries
        for item in query.citations
        if item.selection_status == "adopted"
    } == set(selected_ids)


class _NonFakeCaseClient:
    provider_name = "TEST_MCP_CASE_PROVIDER"

    def search_cases(self, request):
        return FakeCaseRetrievalProvider().search_cases(request)


class _CaseRankingGateway:
    def __init__(self, *, db):
        self.db = db

    def generate(self, *, messages, task_type, json_schema, prompt_version, skill_name):
        assert task_type == "case_retrieval_recommendation"
        assert prompt_version == "case-factor-ranking.v1"
        assert skill_name == "Case Comparison Skill"
        raw = messages[-1]["content"]
        payload = json.loads(raw[raw.index("{") :])
        return json.dumps(
            {
                "recommendations": [
                    {
                        "citation_id": item["citation_id"],
                        "rank": index + 1,
                        "similar_facts": ["仅引用候选摘要中的合同关系"],
                        "differences": ["候选摘要未说明通知事实"],
                        "deciding_reason": "裁判理由需阅读来源原文核验",
                        "usable_points": "可用于核对争点因素，不自动作为法律结论",
                        "risks": ["摘要信息有限"],
                        "support_value": "unassessed",
                    }
                    for index, item in enumerate(payload["candidates"])
                ],
            },
            ensure_ascii=False,
        ), {"provider": "test", "model": "test", "latency_ms": 1}


def test_real_candidate_ranking_is_query_scoped_and_does_not_adopt(
    monkeypatch, db: Session
) -> None:
    case, _ = _ready_case(db)
    service = CaseRetrievalService(db, client=_NonFakeCaseClient())
    run = service.generate_queries(case, reason="生成", operation_id="rank-real:generate")
    query = run.queries[0]
    service.confirm_query(case, query.id, reason="确认", operation_id="rank-real:confirm")
    service.run_query(case, query.id, operation_id="rank-real:run")
    monkeypatch.setattr("app.services.case_retrieval.service.LLMGateway", _CaseRankingGateway)

    ranked = service.rank_query_cases(case, query.id, operation_id="rank-real:rank")

    assert {item.provider_rank for item in ranked.citations} == set(
        range(1, len(ranked.citations) + 1)
    )
    assert all(item.ranking_model_version == "case-factor-ranking.v1" for item in ranked.citations)
    assert all(
        json.loads(item.ranking_features_json)["execution_mode"] == "llm"
        for item in ranked.citations
    )
    assert all(item.selection_status == "pending" for item in ranked.citations)
