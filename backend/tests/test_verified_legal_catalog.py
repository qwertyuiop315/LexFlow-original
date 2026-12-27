import json

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services import integration_status
from app.services.ai_legal_workbench import catalog
from app.services.case_comparison.service import CaseComparisonService
from app.services.case_retrieval.normalizer import normalize_records
from app.services.case_retrieval.providers.factory import create_case_retrieval_provider
from app.services.case_retrieval.schemas import CaseSearchRequest
from app.services.case_retrieval.service import CaseRetrievalService
from app.services.legal_research.normalizer import normalize_sources
from app.services.legal_research.providers.factory import create_legal_research_provider
from app.services.legal_research.schemas import LegalSearchRequest
from app.services.legal_research.validator import validate_sources
from app.services.verified_legal_catalog import (
    VerifiedCaseRetrievalProvider,
    VerifiedLegalResearchProvider,
)
from tests.legal_research_helpers import add_published_research, add_research_case


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    yield session
    session.close()
    engine.dispose()


def test_official_articles_are_source_text_with_valid_hashes():
    provider = create_legal_research_provider(
        environment={"LEGAL_RESEARCH_PROVIDER": "verified_catalog"}
    )
    request = LegalSearchRequest(
        case_type="AI声音人格权",
        issue_title="合成声音使用是否需要本人授权",
        abstract_facts=["涉及原始录音、合成语音及授权范围。"],
        max_results=50,
    )
    rows = provider.search_laws(request)
    assert provider.provider_name == "VERIFIED_CATALOG" and len(rows) == 18
    voice = next(row for row in rows if row.article_number == "第一千零二十三条")
    assert "自然人声音的保护" in voice.article_text
    assert "参照适用肖像权保护" in voice.article_text
    assert all(
        row.provider == "VERIFIED_CATALOG"
        and row.content_kind == "ARTICLE_TEXT"
        and row.source_url.startswith("https://")
        for row in rows
    )
    hashes = {law["source"]["sha256"] for law in catalog()["laws"]}
    assert all(row.raw_response_reference.removeprefix("sha256:") in hashes for row in rows)
    assert all(
        validation.status == "VALID"
        for row, validation in validate_sources(normalize_sources(rows), request)
    )
    assert provider.get_law_article(voice.provider_record_id) == voice


def test_no_irrelevant_law_or_fabricated_case_metadata():
    legal = VerifiedLegalResearchProvider()
    assert (
        legal.search_laws(
            LegalSearchRequest(
                case_type="运输合同",
                issue_title="货物灭失",
                abstract_facts=["运输途中货物损失。"],
                document_types=["LOCAL_REGULATION"],
            )
        )
        == []
    )
    provider = create_case_retrieval_provider(
        environment={
            "CASE_RETRIEVAL_PROVIDER": "verified_catalog",
            "CASE_RETRIEVAL_ALLOW_FAKE": "false",
        }
    )
    cases = provider.search_cases(
        CaseSearchRequest(case_type="AI纠纷", confirmed_terms=["声音"], max_results=50)
    )
    assert len(cases) == 7 and cases[0].provider_record_id == "cn-ai-voice-yin"
    assert all(row.judgment_date is None for row in cases)
    unknown = next(row for row in cases if row.provider_record_id == "cn-ai-hallucination-liang")
    assert unknown.case_number is None and unknown.court_name is None
    assert all(row.content_kind == "SUMMARY_ONLY" for row in normalize_records(cases))
    filtered = provider.search_cases(
        CaseSearchRequest(case_type="AI声音人格权", court_levels=["基层人民法院"])
    )
    assert len(filtered) == 4
    assert provider.search_cases(CaseSearchRequest(case_type="AI纠纷", jurisdiction="US")) == []


def test_live_case_retrieval_and_rule_comparison_are_grounded_in_actual_cases(db, monkeypatch):
    monkeypatch.setenv("CASE_RETRIEVAL_PROVIDER", "verified_catalog")
    case, issue = add_research_case(db, title="AI声音案件取证研读")
    case.case_type = "AI声音人格权"
    issue.title = "合成声音使用是否需要本人授权"
    db.commit()
    add_published_research(db, case, issue)
    retrieval = CaseRetrievalService(db, client=VerifiedCaseRetrievalProvider())
    run = retrieval.generate_queries(case, reason="选择真实类案", operation_id="official:generate")
    query = run.queries[0]
    retrieval.confirm_query(
        case, query.id, reason="确认关键词及法域", operation_id="official:confirm"
    )
    retrieval.run_query(case, query.id, operation_id="official:run")
    citation = next(
        item for item in query.citations if item.source.provider_record_id == "cn-ai-voice-yin"
    )
    for item in query.citations:
        retrieval.decide_citation(
            case,
            item.id,
            selection_status="adopted" if item.id == citation.id else "rejected",
            legal_treatment="neutral",
            reason="以公开法院摘要核对声音授权；裁判日期待查原件",
            operation_id=f"official:review:{item.id}",
        )
    retrieval.publish_run(
        case, run.id, reason="形成可引用类案输入", operation_id="official:publish"
    )
    output = CaseComparisonService(db).generate_comparison(
        case, reason="形成来源规则对照", operation_id="official:compare"
    )
    content = json.loads(output.content)
    meta = json.loads(output.meta_json)
    assert meta["provider"] == "VERIFIED_CASE_RULES" and meta["execution_mode"] == "deterministic"
    assert content["items"][0]["case_number"] == "（2023）京0491民初12142号"
    assert content["items"][0]["judgment_date"] is None
    assert "声音" in output.content and "工程量" not in output.content
    assert json.loads(output.input_snapshot_json)["retrieval_run_id"] == run.id


def test_local_official_integrations_have_no_fake_or_remote_connection_claim(db):
    env = {
        "LEGAL_RESEARCH_PROVIDER": "verified_catalog",
        "CASE_RETRIEVAL_PROVIDER": "verified_catalog",
    }
    rows = integration_status.integration_statuses(db, environment=env)
    assert all(
        row["configured"] and row["mode"] == "local" and not row["missing_fields"]
        for row in rows
        if row["code"] != "llm"
    )
    for code in ["legal_research", "case_retrieval"]:
        result = integration_status.test_integration_connection(code, db, environment=env)
        assert result["success"] and result["provider"].startswith("VERIFIED")
