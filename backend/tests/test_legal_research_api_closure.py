from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models, schemas
from app.api import issues as issues_api
from app.database import get_db
from app.services.analyses import generation as analysis_generation
from app.services.legal_research import LegalResearchService
from app.services.legal_research import service as research_service
from app.services.legal_research.providers import mcp_transport
from tests.legal_research_helpers import FlakyLegalProvider, add_research_case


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


def operation(client: TestClient, method: str, path: str, body: dict, operation_id: str):
    return client.request(
        method,
        path,
        json={**body, "operation_id": operation_id},
        headers={"Idempotency-Key": operation_id},
    )


def test_fake_mcp_public_api_closes_research_and_unlocks_analysis(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, issue = add_research_case(db)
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

    def no_network(*_args, **_kwargs):
        raise AssertionError("FAKE_MCP acceptance flow attempted a network connection")

    monkeypatch.setattr(mcp_transport, "urlopen", no_network)
    monkeypatch.setattr(
        analysis_generation,
        "legal_analysis",
        lambda *_args: {
            "core_conclusion": "虚构测试结论",
            "risk_level": "中",
            "main_reasons": ["虚构测试理由"],
            "legal_directions": ["模型分析方向，不作为法律依据"],
            "counter_arguments": [],
            "uncertainties": [],
            "evidence_needs": [],
            "next_actions": [],
            "confidence": "中",
        },
    )

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        client = TestClient(main.app)
        generated = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/generate-queries",
            {"reason": "生成虚构检索条件"},
            "closure:generate",
        )
        assert generated.status_code == 200
        run = generated.json()
        assert run["support_plans"]
        for plan in run["support_plans"]:
            reviewed = operation(
                client,
                "PATCH",
                f"/cases/{case.id}/legal-research/support-plans/{plan['id']}",
                {"review_reason": "确认法律支撑计划", "reviewer": "测试律师"},
                f"closure:plan:{plan['id']}",
            )
            assert reviewed.status_code == 200
            assert reviewed.json()["review_status"] == "confirmed"
        initial = run["queries"][0]

        confirmed_initial = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/queries/{initial['id']}/confirm",
            {"reason": "确认初始检索条件"},
            "closure:confirm-initial",
        )
        assert confirmed_initial.status_code == 200

        revised = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/queries/{initial['id']}",
            {
                "reason": "创建可追溯修订",
                "necessary_amounts": ["500万元"],
                "confirmed_terms": ["建设工程合同纠纷", "付款义务"],
                "document_types": ["LAW", "JUDICIAL_INTERPRETATION"],
            },
            "closure:revise",
        )
        assert revised.status_code == 200
        current = revised.json()
        assert current["id"] != initial["id"]
        assert current["parent_query_id"] == initial["id"]
        assert current["revision"] == initial["revision"] + 1
        assert current["necessary_amounts"] == ["500万元"]

        confirmed = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/queries/{current['id']}/confirm",
            {"reason": "确认修订后的检索条件"},
            "closure:confirm-current",
        )
        assert confirmed.status_code == 200
        executed = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/queries/{current['id']}/run",
            {"reason": "执行虚构 provider"},
            "closure:run",
        )
        assert executed.status_code == 200
        query = executed.json()
        assert query["status"] == "executed"
        assert {item["source"]["provider"] for item in query["citations"]} == {"FAKE_MCP"}

        sources = client.get(f"/cases/{case.id}/legal-research/sources")
        assert sources.status_code == 200
        assert {item["provider"] for item in sources.json()} == {"FAKE_MCP"}

        valid = next(
            item for item in query["citations"] if item["source"]["validation_status"] == "VALID"
        )
        warning = next(
            item
            for item in query["citations"]
            if item["source"]["validation_status"] in {"VALID_WITH_WARNING", "UNKNOWN"}
        )
        invalid = [
            item for item in query["citations"] if item["source"]["validation_status"] == "INVALID"
        ]
        unacknowledged = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/citations/{warning['id']}",
            {
                "reason": "尝试采用尚未确认警告的虚构来源",
                "selection_status": "adopted",
                "selected_excerpt": None,
                "acknowledge_warning": False,
            },
            "closure:warning-without-ack",
        )
        assert unacknowledged.status_code == 409
        assert unacknowledged.json()["detail"]["code"] == "LEGAL_RESEARCH_SOURCE_VALIDATION_FAILED"
        acknowledged = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/citations/{warning['id']}",
            {
                "reason": "明确确认虚构来源的效力警告",
                "selection_status": "adopted",
                "selected_excerpt": None,
                "acknowledge_warning": True,
            },
            "closure:warning-with-ack",
        )
        assert acknowledged.status_code == 200
        assert acknowledged.json()["warning_acknowledged_at"] is not None
        warning_rejected = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/citations/{warning['id']}",
            {
                "reason": "保留确认记录但不将警告来源用于分析",
                "selection_status": "rejected",
                "selected_excerpt": None,
                "acknowledge_warning": False,
            },
            "closure:warning-reject",
        )
        assert warning_rejected.status_code == 200
        adopted = operation(
            client,
            "PATCH",
            f"/cases/{case.id}/legal-research/citations/{valid['id']}",
            {
                "reason": "采用虚构 VALID 来源",
                "selection_status": "adopted",
                "selected_excerpt": None,
                "acknowledge_warning": False,
            },
            "closure:adopt",
        )
        assert adopted.status_code == 200
        assert invalid
        assert all(item["selection_status"] == "pending" for item in invalid)

        other_valid_ids: list[int] = []
        for slot_query in run["queries"][1:]:
            other_confirmed = operation(
                client,
                "POST",
                f"/cases/{case.id}/legal-research/queries/{slot_query['id']}/confirm",
                {"reason": "确认其他支撑槽位查询"},
                f"closure:confirm:{slot_query['id']}",
            )
            assert other_confirmed.status_code == 200
            other_executed = operation(
                client,
                "POST",
                f"/cases/{case.id}/legal-research/queries/{slot_query['id']}/run",
                {"reason": "执行其他支撑槽位查询"},
                f"closure:run:{slot_query['id']}",
            )
            assert other_executed.status_code == 200
            other_valid = next(
                item
                for item in other_executed.json()["citations"]
                if item["source"]["validation_status"] == "VALID"
            )
            other_adopted = operation(
                client,
                "PATCH",
                f"/cases/{case.id}/legal-research/citations/{other_valid['id']}",
                {
                    "reason": "采用其他支撑槽位的虚构 VALID 来源",
                    "selection_status": "adopted",
                    "selected_excerpt": None,
                    "acknowledge_warning": False,
                },
                f"closure:adopt:{other_valid['id']}",
            )
            assert other_adopted.status_code == 200
            other_valid_ids.append(other_valid["id"])

        published = operation(
            client,
            "POST",
            f"/cases/{case.id}/legal-research/publish",
            {"run_id": run["id"], "reason": "发布虚构研究"},
            "closure:publish",
        )
        assert published.status_code == 200
        assert published.json()["published_version"] == 1

        analysis = client.post(f"/cases/{case.id}/work-units/{analysis_unit.id}/run")
        assert analysis.status_code == 200
        output = db.get(models.AIOutput, analysis.json()["ai_output_id"])
        assert output is not None
        snapshot = json.loads(output.input_snapshot_json)
        assert snapshot["legal_research_run_id"] == run["id"]
        assert snapshot["citation_ids"] == sorted([valid["id"], *other_valid_ids])
        assert all(
            item_id not in snapshot["citation_ids"] for item_id in [row["id"] for row in invalid]
        )
        metadata = json.loads(output.meta_json)
        assert metadata["structured"]["legal_directions"] == ["模型分析方向，不作为法律依据"]
        assert [item["citation_id"] for item in metadata["legal_citations"]] == sorted(
            [valid["id"], *other_valid_ids]
        )
    finally:
        main.app.dependency_overrides.clear()


def test_issue_adoption_publishes_before_legal_research_preparation(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, issue = add_research_case(db)

    def unexpected_research_initialization(*_args, **_kwargs):
        raise AssertionError("争点发布事务不得初始化法律研究")

    monkeypatch.setattr(
        LegalResearchService,
        "generate_queries",
        unexpected_research_initialization,
    )

    result = issues_api.adopt_issues(
        case.id,
        schemas.IssuePublishRequest(
            operation_id="issue-adopt-auto-research",
            reason="采用虚构争点",
        ),
        db,
        idempotency_key="issue-adopt-auto-research",
    )

    assert result.new_version == case.issue_version
    assert db.query(models.LegalResearchRun).filter_by(case_id=case.id).count() == 0
    event = (
        db.query(models.WorkflowEvent)
        .filter_by(
            case_id=case.id,
            event_type="ISSUE_VERSION_PUBLISHED",
        )
        .one()
    )
    event_payload = json.loads(event.payload_json)
    assert event_payload["operation_id"] == "issue-adopt-auto-research"
    assert "legal_research_run_id" not in event_payload
    assert db.query(models.LegalSourceRecord).filter_by(case_id=case.id).count() == 0


def test_prepare_draft_returns_structured_error_for_unexpected_failure(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case, _issue = add_research_case(db)

    def fail_preparation(*_args, **_kwargs):
        raise AttributeError("unexpected runtime contract failure")

    monkeypatch.setattr(
        LegalResearchService,
        "prepare_recommendation_draft",
        fail_preparation,
    )

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        response = operation(
            TestClient(main.app, raise_server_exceptions=False),
            "POST",
            f"/cases/{case.id}/legal-research/prepare-draft",
            {"reason": "验证未知异常不会暴露为裸 500", "force": False},
            "prepare-draft-structured-error",
        )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 502
    assert response.json()["detail"] == {
        "code": "LEGAL_RESEARCH_PREPARATION_FAILED",
        "message": "法律依据准备失败，后端未创建研究任务。请稍后重试或联系管理员查看服务日志。",
    }
    assert db.query(models.LegalResearchRun).filter_by(case_id=case.id).count() == 0


def test_round_that_found_nothing_can_be_retried(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    case, _issue = add_research_case(db)
    provider = FlakyLegalProvider(timeouts=set(range(1, 20)))
    monkeypatch.setattr(research_service, "create_legal_research_provider", lambda: provider)
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        client = TestClient(main.app)

        def prepare():
            return operation(
                client,
                "POST",
                f"/cases/{case.id}/legal-research/prepare-draft",
                {"reason": "准备法律依据"},
                "prepare-again",
            )

        timed_out = prepare()
        workspace = client.get(f"/cases/{case.id}/legal-research").json()
        provider.timeouts.clear()
        retried = prepare()
    finally:
        main.app.dependency_overrides.clear()

    assert timed_out.status_code == 504
    assert timed_out.json()["detail"]["message"] == "法律数据服务响应超时。"
    # 失败的一轮照样看得到，每条都写明没成功。
    assert {item["status"] for item in workspace["active_run"]["queries"]} == {"failed"}
    assert retried.status_code == 200, retried.text
    assert retried.json()["id"] == workspace["active_run"]["id"]
    assert {item["status"] for item in retried.json()["queries"]} == {"executed"}


def test_prepare_draft_says_when_the_case_does_not_exist(db: Session) -> None:
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        response = operation(
            TestClient(main.app),
            "POST",
            "/cases/999999/legal-research/prepare-draft",
            {"reason": "准备法律依据"},
            "prepare-missing-case",
        )
    finally:
        main.app.dependency_overrides.clear()

    assert response.status_code == 404
    assert response.json()["detail"] == "未找到案件"
