from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models
from app.database import get_db
from app.services.legal_reasoning.errors import SNAPSHOT_STALE, LegalReasoningRuntimeError
from app.services.legal_reasoning.review_service import (
    REASONING_ADOPTED_EVENT,
    LegalReasoningReviewService,
)
from app.services.legal_reasoning.schemas import (
    ReasoningClaimReviewPatch,
    ReasoningElementReviewPatch,
    ReasoningIssueNodeReviewPatch,
)
from app.services.legal_reasoning.service import LegalReasoningService
from tests.test_legal_reasoning_service import add_ready_case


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


def generated_snapshot(db: Session) -> tuple[int, models.LegalReasoningSnapshot]:
    case_id = add_ready_case(db)
    snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case_id)
    return case_id, snapshot


@pytest.fixture()
def client(db: Session):
    main.app.dependency_overrides[get_db] = lambda: db
    yield TestClient(main.app, raise_server_exceptions=False)
    main.app.dependency_overrides.clear()


def test_latest_snapshot_is_empty_before_the_first_one(db: Session, client: TestClient) -> None:
    case_id = add_ready_case(db)

    response = client.get(f"/cases/{case_id}/reasoning-snapshots/latest")

    assert response.status_code == 200
    assert response.json()["active_snapshot"] is None
    assert response.json()["claims"] == []


def test_snapshot_that_cannot_be_read_is_not_reported_as_missing(
    db: Session, client: TestClient
) -> None:
    case_id, snapshot = generated_snapshot(db)
    db.add(
        models.DecisionTrace(
            case_id=case_id,
            action="人工修订",
            object_type="reasoning_claim",
            object_id=snapshot.claims[0].id,
            ai_suggestion="{}",
            human_revision=json.dumps({"priority": "写坏的修订"}),
            revision_reason="虚构",
        )
    )
    db.commit()

    response = client.get(f"/cases/{case_id}/reasoning-snapshots/latest")

    assert response.status_code == 500


def test_workspace_reads_snapshot_claims_elements_and_issue_nodes(db: Session) -> None:
    case_id, snapshot = generated_snapshot(db)

    workspace = LegalReasoningReviewService(db).get_workspace(case_id)

    assert workspace["active_snapshot"]["id"] == snapshot.id
    assert workspace["active_snapshot"]["status"] == "awaiting_review"
    assert workspace["active_snapshot"]["stale"] is False
    assert len(workspace["claims"]) == 1
    assert len(workspace["elements"]) == 6
    assert len(workspace["issue_nodes"]) == 7
    assert {node["effective"]["importance"] for node in workspace["issue_nodes"]} == {
        "critical",
        "major",
    }
    assert all(node["human_revision"] is None for node in workspace["issue_nodes"])


def test_human_revisions_preserve_ai_original_and_append_decision_history(db: Session) -> None:
    case_id, snapshot = generated_snapshot(db)
    service = LegalReasoningReviewService(db)
    workspace = service.get_workspace(case_id, snapshot.id)
    claim_id = workspace["claims"][0]["id"]
    element_id = workspace["elements"][0]["id"]
    node_id = workspace["issue_nodes"][0]["id"]
    original_claim_relief = db.get(models.ReasoningClaim, claim_id).requested_relief
    original_element_reasoning = db.get(models.ReasoningElement, element_id).reasoning
    original_node = db.get(models.ReasoningIssueNode, node_id)
    original_node_title = original_node.title
    original_node_importance = original_node.importance
    original_ai_output_content = snapshot.ai_output.content

    first_claim_revision = service.revise_claim(
        case_id,
        snapshot.id,
        claim_id,
        ReasoningClaimReviewPatch(requested_relief="请求赔偿经核验的替代采购差价"),
        reason="律师核对诉讼请求",
    )
    second_claim_revision = service.revise_claim(
        case_id,
        snapshot.id,
        claim_id,
        ReasoningClaimReviewPatch(amount_text="人民币100万元"),
        reason="律师补充请求金额",
    )
    element_revision = service.revise_element(
        case_id,
        snapshot.id,
        element_id,
        ReasoningElementReviewPatch(
            fact_status="supported",
            assessment="satisfied",
            reasoning="律师根据正式事实认定该要件已有支持。",
        ),
        reason="律师审查构成要件",
    )
    node_revision = service.revise_issue_node(
        case_id,
        snapshot.id,
        node_id,
        ReasoningIssueNodeReviewPatch(
            title="被告是否应承担违约损害赔偿责任",
            importance="critical",
        ),
        reason="律师规范争点标题",
    )

    db.expire_all()
    claim = db.get(models.ReasoningClaim, claim_id)
    element = db.get(models.ReasoningElement, element_id)
    node = db.get(models.ReasoningIssueNode, node_id)
    assert claim.requested_relief == original_claim_relief
    assert element.reasoning == original_element_reasoning
    assert node.title == original_node_title
    assert node.importance == original_node_importance
    assert db.get(models.AIOutput, snapshot.ai_output_id).content == original_ai_output_content
    assert first_claim_revision["effective"]["requested_relief"] == "请求赔偿经核验的替代采购差价"
    assert second_claim_revision["effective"]["requested_relief"] == "请求赔偿经核验的替代采购差价"
    assert second_claim_revision["effective"]["amount_text"] == "人民币100万元"
    assert element_revision["effective"]["assessment"] == "satisfied"
    assert node_revision["effective"]["title"] == "被告是否应承担违约损害赔偿责任"
    assert json.loads(claim.human_revision)["amount_text"] == "人民币100万元"
    assert json.loads(element.human_revision)["reasoning"] == "律师根据正式事实认定该要件已有支持。"
    traces = (
        db.query(models.DecisionTrace)
        .filter(models.DecisionTrace.case_id == case_id, models.DecisionTrace.action == "人工修订")
        .order_by(models.DecisionTrace.id.asc())
        .all()
    )
    assert len(traces) == 4
    assert sum(trace.object_type == "reasoning_claim" for trace in traces) == 2
    assert all(trace.ai_output_id == snapshot.ai_output_id for trace in traces)
    assert (
        json.loads(traces[1].human_revision)["requested_relief"] == "请求赔偿经核验的替代采购差价"
    )


def test_adoption_projects_only_critical_and_major_nodes_and_advances_issue_version(
    db: Session,
) -> None:
    case_id, snapshot = generated_snapshot(db)
    service = LegalReasoningReviewService(db)
    nodes = service.get_issue_nodes(case_id, snapshot.id)
    major_nodes = [node for node in nodes if node["effective"]["importance"] == "major"]
    excluded_node = major_nodes[0]
    revised_node = major_nodes[1]
    service.revise_issue_node(
        case_id,
        snapshot.id,
        excluded_node["id"],
        ReasoningIssueNodeReviewPatch(importance="minor"),
        reason="该节点不单独形成正式争点",
    )
    service.revise_issue_node(
        case_id,
        snapshot.id,
        revised_node["id"],
        ReasoningIssueNodeReviewPatch(title="违约行为与损失之间是否存在法律上的因果关系"),
        reason="律师规范正式争点标题",
    )

    result = service.adopt_snapshot(
        case_id,
        snapshot.id,
        reason="律师完成请求权与构成要件审查",
        reviewer="测试律师",
    )

    db.expire_all()
    case = db.get(models.Case, case_id)
    adopted = db.get(models.LegalReasoningSnapshot, snapshot.id)
    issues = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.case_id == case_id,
            models.CaseIssue.issue_version == case.issue_version,
        )
        .order_by(models.CaseIssue.id.asc())
        .all()
    )
    excluded = db.get(models.ReasoningIssueNode, excluded_node["id"])
    revised = db.get(models.ReasoningIssueNode, revised_node["id"])
    assert result["status"] == "adopted"
    assert result["old_issue_version"] == 0
    assert result["new_issue_version"] == 1
    assert case.issue_version == 1
    assert adopted.status == "adopted"
    assert adopted.phase == "adopted"
    assert adopted.adopted_version == 1
    assert adopted.adopted_at is not None
    assert adopted.projection_digest
    assert adopted.ai_output.review_status == "已接受"
    assert len(issues) == 6
    assert all(issue.fact_version == case.fact_version for issue in issues)
    assert all(issue.issue_version == 1 for issue in issues)
    assert all(issue.source == "legal_reasoning" for issue in issues)
    assert {issue.importance for issue in issues} <= {"高", "中"}
    assert excluded.projected_case_issue_id is None
    assert revised.projected_case_issue_id is not None
    assert any(issue.title == "违约行为与损失之间是否存在法律上的因果关系" for issue in issues)
    event = (
        db.query(models.WorkflowEvent)
        .filter_by(case_id=case_id, event_type=REASONING_ADOPTED_EVENT)
        .one()
    )
    event_payload = json.loads(event.payload_json)
    assert event_payload["new_issue_version"] == 1
    assert len(event_payload["case_issue_ids"]) == 6
    trace = (
        db.query(models.DecisionTrace)
        .filter_by(
            case_id=case_id,
            action="采用法律推理",
            object_type="legal_reasoning_snapshot",
            object_id=snapshot.id,
        )
        .one()
    )
    assert trace.revision_reason == "律师完成请求权与构成要件审查"


def test_stale_snapshot_cannot_be_revised_or_adopted(db: Session) -> None:
    case_id, snapshot = generated_snapshot(db)
    case = db.get(models.Case, case_id)
    case.claims = "已经变化的新诉讼请求"
    db.commit()
    service = LegalReasoningReviewService(db)
    node_id = service.get_issue_nodes(case_id, snapshot.id)[0]["id"]

    with pytest.raises(LegalReasoningRuntimeError) as revision_error:
        service.revise_issue_node(
            case_id,
            snapshot.id,
            node_id,
            ReasoningIssueNodeReviewPatch(title="不应保存的标题"),
            reason="输入已经变化",
        )
    assert revision_error.value.code == SNAPSHOT_STALE

    with pytest.raises(LegalReasoningRuntimeError) as adoption_error:
        service.adopt_snapshot(case_id, snapshot.id, reason="不应采用")
    assert adoption_error.value.code == SNAPSHOT_STALE
    assert adoption_error.value.details["stale_reason"] == "reasoning_input_changed"
    assert db.get(models.Case, case_id).issue_version == 0
    assert db.query(models.CaseIssue).filter_by(case_id=case_id).count() == 0


def test_adoption_failure_rolls_back_version_projection_event_and_trace(
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case_id, snapshot = generated_snapshot(db)
    service = LegalReasoningReviewService(db)

    def fail_projection(*_args, **_kwargs):
        raise RuntimeError("forced projection failure")

    monkeypatch.setattr(service, "_project_issues", fail_projection)
    with pytest.raises(RuntimeError, match="forced projection failure"):
        service.adopt_snapshot(case_id, snapshot.id, reason="触发事务回滚")

    db.expire_all()
    case = db.get(models.Case, case_id)
    rolled_back = db.get(models.LegalReasoningSnapshot, snapshot.id)
    assert case.issue_version == 0
    assert rolled_back.status == "awaiting_review"
    assert rolled_back.adopted_version is None
    assert rolled_back.projection_digest is None
    assert db.query(models.CaseIssue).filter_by(case_id=case_id).count() == 0
    assert (
        db.query(models.WorkflowEvent)
        .filter_by(case_id=case_id, event_type=REASONING_ADOPTED_EVENT)
        .count()
        == 0
    )
    assert (
        db.query(models.DecisionTrace).filter_by(case_id=case_id, action="采用法律推理").count()
        == 0
    )
