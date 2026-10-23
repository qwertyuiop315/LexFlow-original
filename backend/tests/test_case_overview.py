from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import main, models


def test_source_bound_legal_documents_count_without_publishing_formal_report():
    import json
    db, engine = make_db()
    try:
        case = models.Case(title="AI 声音工作区", claimant="申请人", employer="相对方",
                           case_type="声音人格权", raw_facts="核对合成声音与授权。")
        db.add(case)
        db.flush()
        db.add_all([
            models.Document(case_id=case.id, filename="取证方案.md", file_type="txt",
                            processing_status="derived", parsed_json=json.dumps({
                                "source_type": "verified_legal_document", "report_id": "saved-report"})),
            models.Document(case_id=case.id, filename="录音合同.pdf", file_type="pdf", parsed_json="{}"),
            models.Document(case_id=case.id, filename="OCR识别.txt", file_type="txt",
                            parsed_json=json.dumps({"source_type": "ocr_case_archive"})),
        ])
        db.commit()
        overview = main.list_case_overviews(db)[0]
        assert overview.legal_document_count == 1
        assert overview.case.report_version == 0
        assert main.list_case_overviews(db)[0].case.material_version == case.material_version
    finally:
        db.close()
        engine.dispose()


def make_db() -> tuple[Session, object]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    models.Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)(), engine


def test_case_overview_empty_database() -> None:
    db, engine = make_db()
    try:
        assert main.list_case_overviews(db) == []
    finally:
        db.close()
        engine.dispose()


def test_case_overview_projects_actionable_case_state() -> None:
    db, engine = make_db()
    try:
        case = models.Case(
            title="测试劳动争议",
            claimant="申请人",
            employer="被申请人",
            case_type="劳动争议",
            workflow_mode="ai_case",
            raw_facts="申请人主张被申请人违法解除劳动合同。",
        )
        db.add(case)
        db.flush()
        db.add(
            models.AIOutput(
                case_id=case.id,
                output_type="fact_extraction",
                title="事实整理草稿",
                content="{}",
                version=2,
            )
        )
        db.commit()

        overview = main.list_case_overviews(db)

        assert len(overview) == 1
        assert overview[0].case.id == case.id
        assert overview[0].stage_code == "materials"
        assert overview[0].stage_label == "材料处理"
        assert overview[0].status == "pending_review"
        assert overview[0].blocker_count > 0
        assert overview[0].latest_action == "事实整理草稿 · V2"
        assert overview[0].latest_action_at is not None
    finally:
        db.close()
        engine.dispose()


def test_case_overview_query_count_is_constant_for_many_cases() -> None:
    db, engine = make_db()
    try:
        db.add_all([
            models.Case(
                title=f"批量案件 {index}",
                claimant="申请人",
                employer="被申请人",
                summary="案件摘要",
            )
            for index in range(25)
        ])
        db.commit()
        statements: list[str] = []

        @event.listens_for(engine, "before_cursor_execute")
        def count_selects(_, __, statement, ___, ____, _____) -> None:
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        overview = main.list_case_overviews(db, limit=100, offset=0)

        assert len(overview) == 25
        assert len(statements) == 9
    finally:
        db.close()
        engine.dispose()


def test_case_overview_honors_limit_and_offset() -> None:
    db, engine = make_db()
    try:
        db.add_all([
            models.Case(
                title=f"分页案件 {index}",
                claimant="申请人",
                employer="被申请人",
                summary="案件摘要",
            )
            for index in range(5)
        ])
        db.commit()

        first_page = main.list_case_overviews(db, limit=2, offset=0)
        second_page = main.list_case_overviews(db, limit=2, offset=2)

        assert len(first_page) == 2
        assert len(second_page) == 2
        assert {item.case.id for item in first_page}.isdisjoint(
            item.case.id for item in second_page
        )
    finally:
        db.close()
        engine.dispose()
