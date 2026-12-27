from __future__ import annotations

import io

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models, schemas
from app.api import cases as cases_api
from app.api import facts as facts_api
from app.api import issues as issues_api
from app.database import get_db
from app.services import documents as document_service
from app.services.facts.publishing import FACT_VERSION_PUBLISHED_EVENT
from app.services.issues.publishing import ISSUE_VERSION_PUBLISHED_EVENT
from app.services.lookup import require_case
from app.services.storage import LocalStorageService


def make_db() -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record):
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    models.Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_case_archive_restore_and_permanent_delete() -> None:
    db = make_db()
    try:
        case = models.Case(title="可恢复案件", claimant="甲", employer="乙", status="fact_review")
        db.add(case)
        db.flush()
        db.add(
            models.Document(
                case_id=case.id, filename="事实.txt", file_type="txt", raw_text="虚构测试文本"
            )
        )
        db.add(models.CaseFact(case_id=case.id, ai_fact="测试事实"))
        db.commit()
        case_id = case.id

        archived = cases_api.delete_case(case_id, db)
        assert archived.status == "deleted"
        assert db.query(models.Case).filter_by(id=case_id).one().deleted_at is not None
        assert cases_api.list_cases(db) == []
        with pytest.raises(HTTPException) as exc_info:
            require_case(db, case_id)
        assert exc_info.value.status_code == 404

        restored = cases_api.restore_case(case_id, db)
        assert restored.deleted_at is None
        assert db.query(models.Case).filter_by(id=case_id).one().status == "fact_review"

        cases_api.delete_case(case_id, db)
        deleted = cases_api.permanently_delete_case(
            case_id,
            schemas.CasePermanentDeleteRequest(
                confirmation_title="可恢复案件", operation_id="purge-1"
            ),
            db,
        )
        assert deleted["status"] == "permanently_deleted"
        assert db.query(models.Case).filter_by(id=case_id).one_or_none() is None
        assert db.query(models.Document).filter_by(case_id=case_id).count() == 0
        assert db.query(models.CaseFact).filter_by(case_id=case_id).count() == 0
    finally:
        db.close()


def test_case_lifecycle_public_api() -> None:
    db = make_db()
    case = models.Case(title="API 回收站案件", claimant="甲", employer="乙")
    db.add(case)
    db.commit()
    db.refresh(case)

    def override_db():
        yield db

    main.app.dependency_overrides[get_db] = override_db
    client = TestClient(main.app)
    try:
        assert [item["id"] for item in client.get("/cases").json()] == [case.id]
        archived = client.delete(f"/cases/{case.id}")
        assert archived.status_code == 200
        assert client.get("/cases").json() == []
        assert [item["id"] for item in client.get("/cases/trash").json()] == [case.id]
        assert client.get(f"/cases/{case.id}").status_code == 404

        restored = client.post(f"/cases/{case.id}/restore")
        assert restored.status_code == 200
        assert restored.json()["status"] == "created"

        client.delete(f"/cases/{case.id}")
        mismatch = client.request(
            "DELETE",
            f"/cases/{case.id}/permanent",
            json={"confirmation_title": "错误标题", "operation_id": "purge-api-1"},
        )
        assert mismatch.status_code == 422
        deleted = client.request(
            "DELETE",
            f"/cases/{case.id}/permanent",
            json={"confirmation_title": case.title, "operation_id": "purge-api-2"},
        )
        assert deleted.status_code == 200
        assert client.get("/cases/trash").json() == []
    finally:
        main.app.dependency_overrides.clear()
        db.close()


def test_adopt_facts_is_one_transaction_and_idempotent() -> None:
    db = make_db()
    try:
        case = models.Case(
            title="事实采用", claimant="甲", employer="乙", material_version=1, fact_version=0
        )
        db.add(case)
        db.flush()
        fact = models.CaseFact(
            case_id=case.id, ai_fact="AI 事实", status="待确认", material_version=1, fact_version=0
        )
        db.add(fact)
        db.commit()

        payload = schemas.FactPublishRequest(
            operation_id="facts-adopt-1", reason="律师采用当前事实"
        )
        result = facts_api.adopt_facts(case.id, payload, db, idempotency_key=payload.operation_id)
        db.refresh(case)
        db.refresh(fact)
        replay = facts_api.adopt_facts(case.id, payload, db, idempotency_key=payload.operation_id)
        second_operation = facts_api.adopt_facts(
            case.id,
            schemas.FactPublishRequest(operation_id="facts-adopt-2", reason="重复采用不应增加版本"),
            db,
            idempotency_key="facts-adopt-2",
        )

        assert result.new_version == 1
        assert result.replayed is False
        assert replay.replayed is True
        assert second_operation.replayed is True
        assert case.fact_version == 1
        assert fact.status == "已确认"
        assert (
            db.query(models.WorkflowEvent)
            .filter_by(event_type=FACT_VERSION_PUBLISHED_EVENT)
            .count()
            == 1
        )
    finally:
        db.close()


def test_permanent_delete_removes_stored_case_files(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = make_db()
    storage = LocalStorageService(tmp_path / "objects")
    key = "cases/1/test-file.txt"
    storage.put(key, io.BytesIO(b"fictional material"), "text/plain")
    monkeypatch.setattr(document_service, "get_storage_service", lambda provider=None: storage)
    try:
        case = models.Case(title="含文件案件", claimant="甲", employer="乙")
        db.add(case)
        db.flush()
        db.add(
            models.Document(
                case_id=case.id,
                filename="test-file.txt",
                original_filename="test-file.txt",
                file_type="txt",
                mime_type="text/plain",
                storage_provider="local",
                storage_key=key,
                raw_text="虚构材料",
            )
        )
        db.commit()
        cases_api.delete_case(case.id, db)
        cases_api.permanently_delete_case(
            case.id,
            schemas.CasePermanentDeleteRequest(
                confirmation_title=case.title, operation_id="purge-file-1"
            ),
            db,
        )
        assert not storage.exists(key)
    finally:
        db.close()


def test_adopt_issues_confirms_and_publishes_once() -> None:
    db = make_db()
    try:
        case = models.Case(
            title="争点采用", claimant="甲", employer="乙", fact_version=1, issue_version=0
        )
        db.add(case)
        db.flush()
        issue = models.CaseIssue(
            case_id=case.id, title="是否构成违约", status="AI建议", fact_version=1, issue_version=0
        )
        db.add(issue)
        db.commit()

        payload = schemas.IssuePublishRequest(
            operation_id="issues-adopt-1", reason="律师采用当前争点"
        )
        result = issues_api.adopt_issues(case.id, payload, db, idempotency_key=payload.operation_id)
        db.refresh(case)
        db.refresh(issue)
        second_operation = issues_api.adopt_issues(
            case.id,
            schemas.IssuePublishRequest(
                operation_id="issues-adopt-2", reason="重复采用不应增加版本"
            ),
            db,
            idempotency_key="issues-adopt-2",
        )

        assert result.new_version == 1
        assert case.issue_version == 1
        assert issue.status == "人工确认"
        assert issue.issue_version == 1
        assert second_operation.replayed is True
        event = (
            db.query(models.WorkflowEvent).filter_by(event_type=ISSUE_VERSION_PUBLISHED_EVENT).one()
        )
        assert '"source": "issues_adopt"' in event.payload_json
    finally:
        db.close()
