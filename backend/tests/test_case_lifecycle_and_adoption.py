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
from app.api import memory_candidates as memory_candidates_api
from app.database import get_db
from app.services import document_intake
from app.services import documents as document_service
from app.services import memory as memory_service
from app.services.cases import intake
from app.services.facts import publishing as fact_publishing
from app.services.facts.publishing import FACT_VERSION_PUBLISHED_EVENT
from app.services.issues.publishing import ISSUE_VERSION_PUBLISHED_EVENT
from app.services.lookup import require_case
from app.services.storage import LocalStorageService, StorageError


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


def test_adopt_facts_undoes_everything_when_a_later_step_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = make_db()
    try:
        case = models.Case(
            title="事实采用中断",
            claimant="甲",
            employer="乙",
            workflow_mode="ai_case",
            material_version=1,
            fact_version=0,
        )
        db.add(case)
        db.flush()
        fact = models.CaseFact(
            case_id=case.id, ai_fact="AI 事实", status="待确认", material_version=1, fact_version=0
        )
        db.add(fact)
        db.commit()

        def fail(*_args) -> None:
            raise RuntimeError("模拟后续步骤失败")

        # 失败发生在记下「可以开始争点识别」之后：记事件不能顺手把前面的改动提交掉。
        monkeypatch.setattr(fact_publishing, "reconcile_ai_case_workflow", fail)
        with pytest.raises(RuntimeError, match="模拟后续步骤失败"):
            facts_api.adopt_facts(
                case.id,
                schemas.FactPublishRequest(operation_id="facts-adopt-3", reason="律师采用"),
                db,
                idempotency_key="facts-adopt-3",
            )

        db.refresh(case)
        db.refresh(fact)
        assert case.fact_version == 0
        assert fact.status == "待确认"
        assert db.query(models.WorkflowEvent).count() == 0
    finally:
        db.close()


@pytest.fixture()
def client(tmp_path):
    """和线上一样每个请求各用一个会话：没提交的改动，下一个请求看不到。"""
    engine = create_engine(
        f"sqlite:///{tmp_path / 'requests.db'}", connect_args={"check_same_thread": False}
    )
    models.Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, autoflush=False)

    def one_session_per_request():
        with sessions() as db:
            yield db

    main.app.dependency_overrides[get_db] = one_session_per_request
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()


def call(client: TestClient, method: str, path: str, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.status_code == 200, response.text
    return response.json()


def test_every_request_commits_the_event_it_logged(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("STORAGE_PROVIDER", "local")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "objects"))
    created = call(
        client, "POST", "/cases", json={"title": "事件留存", "claimant": "甲", "employer": "乙"}
    )
    case_path = f"/cases/{created['id']}"
    call(client, "PATCH", f"{case_path}/management", json={"handler": "承办人"})
    call(client, "POST", f"{case_path}/work-records", json={"content": "已核对材料"})
    todo = call(client, "POST", f"{case_path}/todos", json={"title": "补充流水"})
    call(client, "PATCH", f"/todos/{todo['id']}", json={"completed": True})
    call(client, "POST", f"{case_path}/follow-ups", json={"progress": "已联系当事人"})
    trace = call(
        client,
        "POST",
        f"{case_path}/traces",
        json={"ai_suggestion": "原文", "human_revision": "改后", "revision_reason": "更准确"},
    )
    call(client, "POST", f"/memory/from-trace/{trace['id']}")
    evidence = call(client, "POST", f"{case_path}/workflow/run-evidence")[0]
    call(client, "PATCH", f"/evidences/{evidence['id']}", json={"strength": "high"})
    for step in ("run-analysis", "run-draft", "run-risk"):
        call(client, "POST", f"{case_path}/workflow/{step}")
    document = call(
        client,
        "POST",
        f"{case_path}/documents/upload",
        files={"file": ("说明.txt", "虚构材料".encode(), "text/plain")},
    )
    call(client, "DELETE", f"{case_path}/documents/{document['id']}")

    logged = {item["event_type"] for item in call(client, "GET", f"{case_path}/workflow/events")}
    assert logged >= {
        "case_created",
        "case_management_updated",
        "work_record_added",
        "todo_added",
        "todo_updated",
        "follow_up_added",
        "decision_trace_created",
        "memory_created",
        "evidence_generated",
        "evidence_updated",
        "analysis_generated",
        "draft_generated",
        "risk_generated",
        "document_uploaded",
        "document_deleted",
    }


def add_case_with_memories(db: Session, **fields) -> tuple[models.Case, list[models.LegalMemory]]:
    """两条知识：一条来自已批准的工作单元，一条来自决策留痕。"""
    case = models.Case(title="知识来源案件", claimant="甲", employer="乙", **fields)
    db.add(case)
    db.flush()
    unit = models.WorkUnit(
        case_id=case.id, code="integrated_argument", title="综合论证", sequence=1, status="已批准"
    )
    trace = models.DecisionTrace(
        case_id=case.id, ai_suggestion="原文", human_revision="改后", revision_reason="更准确"
    )
    db.add_all([unit, trace])
    db.commit()
    return case, [
        memory_service.create_memory_candidate(db, case, unit),
        memory_service.create_memory_from_trace(db, case, trace),
    ]


def test_memory_is_labelled_with_the_type_of_its_case() -> None:
    db = make_db()
    try:
        _, memories = add_case_with_memories(db, case_type="合同纠纷")
        for memory in memories:
            assert "合同纠纷" in memory.tags
            assert "合同纠纷" in memory.scenario
            assert "劳动" not in memory.tags + memory.scenario + memory.legal_issue
    finally:
        db.close()


def test_memory_cannot_be_decided_while_its_case_is_in_the_recycle_bin() -> None:
    db = make_db()
    try:
        case, memories = add_case_with_memories(db)
        cases_api.delete_case(case.id, db)
        for memory in memories:
            status = memory.status
            with pytest.raises(HTTPException) as exc_info:
                memory_candidates_api.decide_memory(
                    memory.id, schemas.MemoryDecision(action="忽略", reason="不再需要"), db
                )
            assert exc_info.value.status_code == 404
            db.refresh(memory)
            assert memory.status == status
    finally:
        db.close()


def test_failed_upload_keeps_the_events_of_the_files_before_it(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class RejectsSecondFile(LocalStorageService):
        def put(self, key, source, content_type):
            if key.endswith("第二份.txt"):
                raise StorageError("模拟上传失败")
            return super().put(key, source, content_type)

    storage = RejectsSecondFile(tmp_path / "objects")
    monkeypatch.setattr(intake, "get_storage_service", lambda: storage)
    created = call(
        client,
        "POST",
        "/ai-cases",
        data={"title": "两份材料"},
        files=[
            ("files", ("第一份.txt", "虚构材料一".encode(), "text/plain")),
            ("files", ("第二份.txt", "虚构材料二".encode(), "text/plain")),
        ],
    )

    events = call(client, "GET", f"/cases/{created['id']}/workflow/events")
    logged = [item["event_type"] for item in events]
    assert logged.count("document_uploaded") == 1
    assert logged.count("document_upload_failed") == 1
    assert logged.count("ai_case_created") == 1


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


def test_permanent_delete_also_removes_files_left_by_deleted_documents(
    client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Undeletable(LocalStorageService):
        def delete(self, key):
            raise StorageError("模拟删除失败")

    root = tmp_path / "objects"
    storages = {"current": LocalStorageService(root)}
    for module in (document_service, document_intake):
        monkeypatch.setattr(
            module, "get_storage_service", lambda _provider=None: storages["current"]
        )
    created = call(
        client, "POST", "/cases", json={"title": "残留原件", "claimant": "甲", "employer": "乙"}
    )
    case_path = f"/cases/{created['id']}"
    document = call(
        client,
        "POST",
        f"{case_path}/documents/upload",
        files={"file": ("说明.txt", "虚构材料".encode(), "text/plain")},
    )
    storages["current"] = Undeletable(root)
    call(client, "DELETE", f"{case_path}/documents/{document['id']}")
    call(client, "DELETE", case_path)
    confirmation = {"confirmation_title": "残留原件", "operation_id": "purge-leftover"}

    blocked = client.request("DELETE", f"{case_path}/permanent", json=confirmation)
    assert blocked.status_code == 503
    assert [item["id"] for item in call(client, "GET", "/cases/trash")] == [created["id"]]

    storages["current"] = LocalStorageService(root)
    call(client, "DELETE", f"{case_path}/permanent", json=confirmation)
    assert not any(path.is_file() for path in root.rglob("*"))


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
