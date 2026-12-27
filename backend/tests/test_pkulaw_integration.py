from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models
from app.database import get_db
from app.services.analyses import generation as analysis_generation
from app.services.legal_research import service as legal_research_service_module
from app.services.legal_research.errors import LegalResearchError
from app.services.legal_research.providers.factory import create_legal_research_provider
from app.services.legal_research.schemas import LegalSearchRequest
from tests.legal_research_helpers import add_research_case

INTEGRATION_ENABLED = (
    os.getenv("RUN_PKULAW_INTEGRATION_TESTS") == "1"
    and bool(os.getenv("PKULAW_MCP_URL"))
    and bool(os.getenv("PKULAW_MCP_TOKEN"))
)


@pytest.mark.skipif(
    not INTEGRATION_ENABLED,
    reason="Pkulaw integration tests require explicit opt-in and credentials",
)
def test_real_pkulaw_public_keyword_search_is_read_only() -> None:
    environment = dict(os.environ)
    environment["LEGAL_RESEARCH_PROVIDER"] = "pkulaw"
    provider = create_legal_research_provider(environment=environment)
    try:
        sources = provider.search_laws(
            LegalSearchRequest(
                case_type="合同纠纷",
                issue_title="合同违约责任",
                abstract_facts=["当事人不履行合同义务时的违约责任。"],
                legal_relationships=["合同关系"],
                confirmed_terms=["中华人民共和国民法典", "合同", "违约责任"],
                document_types=["LAW"],
                max_results=3,
            )
        )
    except LegalResearchError as error:
        pytest.fail(
            f"stage=search_article code={error.code} "
            f"message={str(error)} error_type={error.details.get('error_type')}"
        )
    assert all(item.provider == "PKULAW_MCP" for item in sources)
    source = next(
        (item for item in sources if item.title == "中华人民共和国民法典"),
        None,
    )
    assert source is not None, f"source_count={len(sources)} civil_code_found=False"
    article_reference = source.model_copy(update={"article_number": "第五百七十七条"})

    try:
        article = provider.get_law_article(
            article_reference.provider_record_id,
            current_source=article_reference,
        )
    except LegalResearchError as error:
        pytest.fail(
            f"stage=get_article code={error.code} "
            f"message={str(error)} error_type={error.details.get('error_type')}"
        )
    try:
        version_status = provider.get_law_version_status(
            article_reference.provider_record_id,
            current_source=article_reference,
        )
    except LegalResearchError as error:
        pytest.fail(
            f"stage=get_law_version_status code={error.code} "
            f"message={str(error)} error_type={error.details.get('error_type')}"
        )

    assert article.provider == "PKULAW_MCP"
    assert article.provider_record_id == article_reference.provider_record_id
    assert article.article_number == "第五百七十七条"
    assert article.article_text
    assert version_status.provider_record_id == article_reference.provider_record_id
    assert version_status.status in {
        "effective",
        "amended",
        "repealed",
        "not_yet_effective",
        "unknown",
    }


@pytest.mark.skipif(
    not INTEGRATION_ENABLED,
    reason="Pkulaw integration tests require explicit opt-in and credentials",
)
def test_real_pkulaw_case_closure_uses_explicit_adoption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    environment = dict(os.environ)
    environment["LEGAL_RESEARCH_PROVIDER"] = "pkulaw"
    delegate = create_legal_research_provider(environment=environment)
    calls = {"search_laws": 0, "get_law_article": 0, "get_law_version_status": 0}

    class CountingProvider:
        provider_name = "PKULAW_MCP"

        def search_laws(self, request):
            calls["search_laws"] += 1
            return delegate.search_laws(request)

        def get_law_article(self, provider_record_id, **kwargs):
            calls["get_law_article"] += 1
            return delegate.get_law_article(provider_record_id, **kwargs)

        def get_law_version_status(self, provider_record_id, **kwargs):
            calls["get_law_version_status"] += 1
            return delegate.get_law_version_status(provider_record_id, **kwargs)

    case, issue = add_research_case(
        db,
        title="完全虚构北大法宝合同争议验收案",
        text="【自然人_001】与【企业_001】签订虚构合同，现仅测试不履行合同义务时的违约责任。",
    )
    analysis_unit = models.WorkUnit(
        case_id=case.id,
        code=f"legal_analysis:{issue.id}",
        title="虚构争点法律分析",
        sequence=4,
        status="待处理",
        parent_issue_id=issue.id,
    )
    db.add(analysis_unit)
    db.commit()

    monkeypatch.setattr(
        legal_research_service_module,
        "create_legal_research_provider",
        lambda: CountingProvider(),
    )
    monkeypatch.setattr(
        analysis_generation,
        "legal_analysis",
        lambda *_args: {
            "core_conclusion": "虚构测试结论",
            "risk_level": "中",
            "main_reasons": ["仅依据已采用法规来源形成虚构分析。"],
            "legal_directions": ["模型分析方向，不作为法律依据。"],
            "counter_arguments": [],
            "uncertainties": [],
            "evidence_needs": [],
            "next_actions": [],
            "confidence": "中",
            "_llm": {"provider": "TEST_STUB", "provider_mode": "ISOLATED_FIXTURE"},
        },
    )

    def override_db():
        yield db

    def operation(client, method, path, body, operation_id):
        return client.request(
            method,
            path,
            json={**body, "operation_id": operation_id},
            headers={"Idempotency-Key": operation_id},
        )

    def assert_status(response, expected, stage):
        if response.status_code == expected:
            return
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = None
        if isinstance(detail, dict):
            code = detail.get("code")
            message = detail.get("message")
        else:
            code = None
            message = detail
        pytest.fail(f"stage={stage} status={response.status_code} code={code} message={message}")

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        generated = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/generate-queries",
            {"reason": "为完全虚构案件生成人工待确认查询"},
            "pkulaw-closure:generate",
        )
        assert_status(generated, 200, "generate_queries")
        run = generated.json()
        initial_query = run["queries"][0]
        revised = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/queries/{initial_query['id']}",
            {
                "reason": "人工限定为公开民法典合同违约责任检索",
                "issue_title": "合同违约责任",
                "abstract_facts": ["当事人不履行合同义务时的违约责任。"],
                "legal_relationships": ["合同关系"],
                "confirmed_terms": ["中华人民共和国民法典", "合同", "违约责任"],
                "document_types": ["LAW"],
            },
            "pkulaw-closure:revise",
        )
        assert_status(revised, 200, "revise_query")
        query = revised.json()
        confirmed = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/queries/{query['id']}/confirm",
            {"reason": "人工确认公开法规检索条件"},
            "pkulaw-closure:confirm",
        )
        assert_status(confirmed, 200, "confirm_query")
        executed = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/queries/{query['id']}/run",
            {"reason": "执行已确认的北大法宝法规检索"},
            "pkulaw-closure:run",
        )
        assert_status(executed, 200, "run_query")
        query = executed.json()
        assert query["status"] == "executed"
        assert query["citations"]
        assert all(item["selection_status"] == "pending" for item in query["citations"]), (
            "provider results must never be adopted automatically"
        )
        assert {item["source"]["provider"] for item in query["citations"]} == {"PKULAW_MCP"}

        eligible = next(
            (
                item
                for item in query["citations"]
                if item["source"]["status"] == "effective"
                and item["source"]["article_text"]
                and item["source"]["validation_status"]
                in {"VALID", "VALID_WITH_WARNING", "UNKNOWN"}
            ),
            None,
        )
        assert eligible is not None, (
            f"citation_count={len(query['citations'])} effective_article_candidate=False"
        )
        for item in query["citations"]:
            if item["source"]["validation_status"] != "INVALID":
                continue
            rejected = operation(
                client,
                "PATCH",
                f"/cases/{case.id}/legal-research/citations/{item['id']}",
                {
                    "reason": "人工明确拒绝未通过校验的法规来源",
                    "selection_status": "rejected",
                    "selected_excerpt": None,
                    "acknowledge_warning": False,
                },
                f"pkulaw-closure:reject:{item['id']}",
            )
            assert_status(rejected, 200, f"reject_citation:{item['id']}")

        needs_ack = eligible["source"]["validation_status"] in {"VALID_WITH_WARNING", "UNKNOWN"}
        adopted = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/citations/{eligible['id']}",
            {
                "reason": "人工核对数据库来源和效力警告后采用",
                "selection_status": "adopted",
                "selected_excerpt": None,
                "acknowledge_warning": needs_ack,
            },
            "pkulaw-closure:adopt",
        )
        assert_status(adopted, 200, "adopt_citation")
        assert adopted.json()["selection_status"] == "adopted"

        published = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/publish",
            {"run_id": run["id"], "reason": "人工发布虚构案件法律研究"},
            "pkulaw-closure:publish",
        )
        assert_status(published, 200, "publish_research")
        assert published.json()["published_version"] == 1

        analysis = client.post(f"/cases/{case.id}/work-units/{analysis_unit.id}/run")
        assert_status(analysis, 200, "run_analysis")
        output = db.get(models.AIOutput, analysis.json()["ai_output_id"])
        assert output is not None
        assert str(eligible["id"]) in output.input_snapshot_json
        assert "PKULAW_MCP" in output.meta_json
        assert calls == {
            "search_laws": 1,
            "get_law_article": 0,
            "get_law_version_status": 0,
        }
    finally:
        main.app.dependency_overrides.clear()
        db.close()
        engine.dispose()
