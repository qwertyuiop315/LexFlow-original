from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models
from app.database import get_db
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


@pytest.fixture()
def client(db: Session):
    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def _ready_case(db: Session, title: str) -> tuple[models.Case, models.CaseIssue]:
    case, issue = add_research_case(db, title=title)
    add_published_research(db, case, issue)
    db.refresh(case)
    db.refresh(issue)
    return case, issue


def _write(client: TestClient, method: str, path: str, operation_id: str, body: dict | None = None):
    payload = {"operation_id": operation_id, "reason": "虚构 API 验收"}
    payload.update(body or {})
    return client.request(method, path, json=payload, headers={"Idempotency-Key": operation_id})


def test_retrieval_and_comparison_api_closure_with_revision_and_idempotency(
    db: Session,
    client: TestClient,
) -> None:
    case, issue = _ready_case(db, "虚构 API 类案闭环")

    generated = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/generate-queries",
        "api:retrieval:generate",
        {"max_results": 5},
    )
    assert generated.status_code == 200
    run_id = generated.json()["id"]
    query = generated.json()["queries"][0]
    assert query["revision"] == 1

    confirmed = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/queries/{query['id']}/confirm",
        "api:retrieval:confirm:1",
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "confirmed"

    revised = _write(
        client,
        "PATCH",
        f"/cases/{case.id}/case-retrieval/queries/{query['id']}",
        "api:retrieval:revise",
        {"confirmed_terms": ["工程价款", "结算证据"]},
    )
    assert revised.status_code == 200
    revised_query = revised.json()
    assert revised_query["revision"] == 2
    assert revised_query["parent_query_id"] == query["id"]

    assert (
        _write(
            client,
            "POST",
            f"/cases/{case.id}/case-retrieval/queries/{revised_query['id']}/confirm",
            "api:retrieval:confirm:2",
        ).status_code
        == 200
    )
    executed = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/queries/{revised_query['id']}/execute",
        "api:retrieval:execute",
    )
    assert executed.status_code == 200
    citations = executed.json()["citations"]
    assert len(citations) == 2
    assert {item["source"]["provider"] for item in citations} == {"FAKE_CASE_PROVIDER"}

    adopted = _write(
        client,
        "PATCH",
        f"/cases/{case.id}/case-retrieval/citations/{citations[0]['id']}",
        "api:retrieval:adopt",
        {"selection_status": "adopted", "legal_treatment": "supporting"},
    )
    assert adopted.status_code == 200
    rejected = _write(
        client,
        "PATCH",
        f"/cases/{case.id}/case-retrieval/citations/{citations[1]['id']}",
        "api:retrieval:reject",
        {"selection_status": "rejected", "legal_treatment": "distinguished"},
    )
    assert rejected.status_code == 200

    published = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/publish",
        "api:retrieval:publish",
        {"run_id": run_id},
    )
    assert published.status_code == 200
    assert published.json()["published_version"] == 1
    assert published.json()["retrieval_digest"]

    workspace = client.get(f"/cases/{case.id}/case-retrieval")
    assert workspace.status_code == 200
    assert workspace.json()["published"] is True
    assert workspace.json()["stale"] is False
    assert len(workspace.json()["candidates"]) == 2
    assert {item["selection_status"] for item in workspace.json()["citation_decisions"]} == {
        "adopted",
        "rejected",
    }

    comparison = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-comparison/generate",
        "api:comparison:generate",
        {"issue_ids": [issue.id]},
    )
    assert comparison.status_code == 200
    output = comparison.json()
    assert output["stale"] is False
    assert len(output["input_snapshot"]["citation_ids"]) == 1
    assert output["input_snapshot"]["citation_ids"] == [citations[0]["id"]]
    assert citations[1]["id"] not in output["input_snapshot"]["citation_ids"]

    replay = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-comparison/generate",
        "api:comparison:generate",
        {"issue_ids": [issue.id]},
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == output["id"]

    outputs = client.get(f"/cases/{case.id}/case-comparison")
    status = client.get(f"/cases/{case.id}/case-comparison/status")
    assert outputs.status_code == status.status_code == 200
    assert len(outputs.json()["outputs"]) == 1
    assert status.json()["current_output"]["id"] == output["id"]


def test_api_blocks_rejected_only_stale_and_cross_case_access(
    db: Session, client: TestClient
) -> None:
    case, _ = _ready_case(db, "虚构 API 阻断案件")
    other_case, _ = _ready_case(db, "虚构 API 其他案件")
    generated = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/generate-queries",
        "api:block:generate",
    )
    run_id = generated.json()["id"]
    query_id = generated.json()["queries"][0]["id"]
    assert (
        _write(
            client,
            "POST",
            f"/cases/{case.id}/case-retrieval/queries/{query_id}/confirm",
            "api:block:confirm",
        ).status_code
        == 200
    )
    executed = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/queries/{query_id}/execute",
        "api:block:execute",
    )
    citations = executed.json()["citations"]
    for citation in citations:
        response = _write(
            client,
            "PATCH",
            f"/cases/{case.id}/case-retrieval/citations/{citation['id']}",
            f"api:block:reject:{citation['id']}",
            {"selection_status": "rejected", "legal_treatment": "adverse"},
        )
        assert response.status_code == 200

    blocked_publish = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-retrieval/publish",
        "api:block:publish",
        {"run_id": run_id},
    )
    assert blocked_publish.status_code == 409
    assert blocked_publish.json()["detail"]["code"] == "CASE_RETRIEVAL_NO_ADOPTED_CASE"

    adopted_after_review = _write(
        client,
        "PATCH",
        f"/cases/{case.id}/case-retrieval/citations/{citations[0]['id']}",
        "api:block:adopt-after-review",
        {"selection_status": "adopted", "legal_treatment": "supporting"},
    )
    assert adopted_after_review.status_code == 200
    assert (
        _write(
            client,
            "POST",
            f"/cases/{case.id}/case-retrieval/publish",
            "api:block:publish-valid",
            {"run_id": run_id},
        ).status_code
        == 200
    )

    cross_query = _write(
        client,
        "POST",
        f"/cases/{other_case.id}/case-retrieval/queries/{query_id}/confirm",
        "api:block:cross-query",
    )
    assert cross_query.status_code == 404
    assert cross_query.json()["detail"]["code"] == "CASE_RETRIEVAL_INPUT_NOT_READY"
    cross_citation = _write(
        client,
        "PATCH",
        f"/cases/{other_case.id}/case-retrieval/citations/{citations[0]['id']}",
        "api:block:cross-citation",
        {"selection_status": "adopted", "legal_treatment": "supporting"},
    )
    assert cross_citation.status_code == 404

    mismatch = client.post(
        f"/cases/{case.id}/case-retrieval/generate-queries",
        json={"operation_id": "api:block:body", "reason": "不一致"},
        headers={"Idempotency-Key": "api:block:header"},
    )
    assert mismatch.status_code == 409
    assert mismatch.json()["detail"]["code"] == "CASE_RETRIEVAL_IDEMPOTENCY_CONFLICT"

    case.fact_version += 1
    db.commit()
    stale = _write(
        client,
        "POST",
        f"/cases/{case.id}/case-comparison/generate",
        "api:block:stale-comparison",
    )
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "CASE_COMPARISON_STALE"
    assert stale.json()["detail"]["details"]["stale_reason"] == "fact_version_changed"

    other_outputs = client.get(f"/cases/{other_case.id}/case-comparison")
    assert other_outputs.status_code == 200
    assert other_outputs.json()["outputs"] == []
