from __future__ import annotations

import os
import subprocess
import sys
import uuid
from contextlib import contextmanager
from pathlib import Path

import psycopg2
import pytest
from psycopg2 import sql
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
HEAD_REVISION = "0030_case_ids"
REASONING_TABLES = {
    "legal_reasoning_snapshots",
    "reasoning_claims",
    "reasoning_elements",
    "reasoning_fact_links",
    "reasoning_issue_nodes",
}
MVP1_TABLES = {
    "cases",
    "work_units",
    "documents",
    "evidences",
    "ai_outputs",
    "decision_traces",
    "legal_memories",
    "case_facts",
    "case_issues",
    "workflow_events",
    "case_work_records",
    "case_todos",
    "case_follow_ups",
}
DOCUMENT_COLUMNS = {
    "original_filename",
    "mime_type",
    "file_size",
    "checksum",
    "storage_provider",
    "storage_key",
    "processing_status",
    "extraction_error",
    "updated_at",
}


def run_alembic(database_url: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["DATABASE_URL"] = database_url
    return subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(BACKEND_DIR / "alembic.ini"), *arguments],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )


@contextmanager
def temporary_postgres_database():
    admin_url = os.getenv("TEST_POSTGRES_URL", "").strip()
    if not admin_url:
        pytest.skip("TEST_POSTGRES_URL is not configured; PostgreSQL migration test was not run")

    parsed = make_url(admin_url)
    database_name = f"lexflow_sprint1a5_{uuid.uuid4().hex[:12]}"
    database_url = parsed.set(database=database_name).render_as_string(hide_password=False)
    admin_connection = psycopg2.connect(admin_url)
    admin_connection.autocommit = True
    try:
        with admin_connection.cursor() as cursor:
            cursor.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))
        yield database_url
    finally:
        with admin_connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                (database_name,),
            )
            cursor.execute(
                sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(database_name))
            )
        admin_connection.close()


def seed_unversioned_mvp1_database(database_url: str) -> None:
    run_alembic(database_url, "upgrade", "0001_baseline")
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP TABLE alembic_version"))
            connection.execute(
                text(
                    "INSERT INTO cases (id, title, claimant, employer, workflow_mode, fact_version, issue_version) "
                    "VALUES (1, '旧案件', '张某', '某公司', 'ai_case', 2, 3)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO documents (id, case_id, filename, file_type, raw_text, uploaded_at) VALUES "
                    "(1, 1, '材料.pdf', 'pdf', '已有解析文本', TIMESTAMP '2026-07-01 10:00:00'), "
                    "(2, 1, '空材料.docx', 'docx', '', TIMESTAMP '2026-07-02 11:00:00'), "
                    "(3, 1, '陈述.txt', 'txt', '陈述内容', TIMESTAMP '2026-07-03 12:00:00')"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO case_facts (id, case_id, ai_fact, human_fact, status, fact_version) "
                    "VALUES (1, 1, '既有事实', '既有事实', '已确认', 2)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO case_issues (id, case_id, title, status, related_fact_ids, issue_version) "
                    "VALUES (1, 1, '既有争点', '人工确认', '[\"1\"]', 3)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO ai_outputs "
                    "(id, case_id, output_type, title, content, review_status, version, fact_version, issue_version) "
                    "VALUES (1, 1, 'legal_analysis', '既有分析', '分析内容', '已接受', 1, 2, 3)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO decision_traces "
                    "(id, case_id, ai_output_id, ai_suggestion, human_revision, revision_reason, action, object_type) "
                    "VALUES (1, 1, 1, 'AI 原始结论', '人工确认结论', '旧库复核记录', '接受', 'AI输出')"
                )
            )
            for table_name in (
                "cases",
                "documents",
                "case_facts",
                "case_issues",
                "ai_outputs",
                "decision_traces",
            ):
                connection.execute(
                    text(
                        f"SELECT setval(pg_get_serial_sequence('{table_name}', 'id'), "
                        f"(SELECT max(id) FROM {table_name}), true)"
                    )
                )
    finally:
        engine.dispose()


def assert_postgres_head_structure(database_url: str) -> None:
    engine = create_engine(database_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert tables >= MVP1_TABLES
        assert {"case_dossiers", "counsel_issue_sets"} <= tables
        assert inspector.get_pk_constraint("case_dossiers")["constrained_columns"] == ["case_id"]
        assert ["case_id", "issue_id", "previous"] in [
            c["column_names"] for c in inspector.get_unique_constraints("counsel_issue_sets")
        ]
        for table in ("case_dossiers", "counsel_issue_sets"):
            (fk,) = inspector.get_foreign_keys(table)
            assert fk["referred_table"] == "cases" and fk["options"]["ondelete"] == "CASCADE"
        assert {
            "repository_history_sources",
            "repository_match_sources",
            "research_decisions",
            "counsel_holds",
            "counsel_releases",
            "counsel_release_events",
        } <= tables
        for name in ("counsel_holds", "counsel_releases", "counsel_release_events"):
            assert f"ix_{name}_case_id" in {item["name"] for item in inspector.get_indexes(name)}
            assert all(
                fk["options"]["ondelete"] == "CASCADE" for fk in inspector.get_foreign_keys(name)
            )
        assert ["release_id", "previous_id"] in [
            item["column_names"]
            for item in inspector.get_unique_constraints("counsel_release_events")
        ]
        assert "ix_counsel_releases_docx_sha256" in {
            item["name"] for item in inspector.get_indexes("counsel_releases")
        }
        assert inspector.get_pk_constraint("repository_history_sources")["constrained_columns"] == [
            "artifact_id",
            "digest",
        ]
        assert (
            inspector.get_foreign_keys("repository_history_sources")[0]["referred_table"]
            == "evidence_artifacts"
        )
        assert {"fact_sources", "redaction_records", "redaction_items", "alembic_version"} <= tables
        assert {item["name"] for item in inspector.get_columns("documents")} >= DOCUMENT_COLUMNS
        assert "analysis_version" in {item["name"] for item in inspector.get_columns("cases")}
        assert {"deleted_at", "deleted_from_status"} <= {
            item["name"] for item in inspector.get_columns("cases")
        }
        assert {"claims", "defenses", "procedural_posture"} <= {
            item["name"] for item in inspector.get_columns("cases")
        }
        assert {"issue_type", "elements_json", "burden_of_proof_json"} <= {
            item["name"] for item in inspector.get_columns("case_issues")
        }
        assert "ix_cases_deleted_at" in {item["name"] for item in inspector.get_indexes("cases")}
        assert "analysis_version" in {item["name"] for item in inspector.get_columns("ai_outputs")}
        assert {"report_version", "report_digest"} <= {
            item["name"] for item in inspector.get_columns("cases")
        }
        assert "report_version" in {item["name"] for item in inspector.get_columns("ai_outputs")}
        assert {
            "ix_documents_case_id",
            "ix_documents_checksum",
            "ix_documents_processing_status",
        } <= {item["name"] for item in inspector.get_indexes("documents")}
        assert {
            "ix_fact_sources_fact_id",
            "ix_fact_sources_document_id",
        } <= {item["name"] for item in inspector.get_indexes("fact_sources")}
        assert {
            "ix_redaction_records_case_id",
            "ix_redaction_records_document_id",
            "ix_redaction_records_source_checksum",
        } <= {item["name"] for item in inspector.get_indexes("redaction_records")}
        assert {"ix_redaction_items_redaction_id"} <= {
            item["name"] for item in inspector.get_indexes("redaction_items")
        }
        assert {
            "detection_mode",
            "policy",
            "error_code",
            "error_message",
            "source_material_version",
        } <= {item["name"] for item in inspector.get_columns("redaction_records")}
        assert {
            "canonical_entity_id",
            "risk_level",
            "detection_method",
            "requires_confirmation",
        } <= {item["name"] for item in inspector.get_columns("redaction_items")}
        assert {
            "ix_redaction_records_case_status",
            "ix_redaction_records_case_source_material_version",
        } <= {item["name"] for item in inspector.get_indexes("redaction_records")}
        assert {
            "ix_redaction_items_canonical_entity_id",
            "ix_redaction_items_redaction_risk",
        } <= {item["name"] for item in inspector.get_indexes("redaction_items")}
        assert tables >= REASONING_TABLES
        assert {
            "case_id",
            "work_unit_id",
            "ai_output_id",
            "framework_code",
            "classification_code",
            "generation_version",
            "adopted_version",
            "material_version",
            "fact_version",
            "source_issue_version",
            "redaction_digest",
            "redaction_references_json",
            "intake_digest",
            "input_hash",
            "output_digest",
            "projection_digest",
        } <= {item["name"] for item in inspector.get_columns("legal_reasoning_snapshots")}
        assert {
            "ix_legal_reasoning_snapshots_case_status",
            "ix_legal_reasoning_snapshots_case_adopted",
            "ix_legal_reasoning_snapshots_case_input_hash",
            "ix_legal_reasoning_snapshots_work_unit",
        } <= {item["name"] for item in inspector.get_indexes("legal_reasoning_snapshots")}
        assert {
            "ix_reasoning_claims_case_snapshot",
            "ix_reasoning_claims_snapshot_review",
            "ix_reasoning_claims_case_type",
        } <= {item["name"] for item in inspector.get_indexes("reasoning_claims")}
        assert {
            "ix_reasoning_elements_snapshot",
            "ix_reasoning_elements_claim_sort",
            "ix_reasoning_elements_case_assessment",
            "ix_reasoning_elements_snapshot_review",
        } <= {item["name"] for item in inspector.get_indexes("reasoning_elements")}

        snapshot_foreign_keys = {
            tuple(item["constrained_columns"]): item
            for item in inspector.get_foreign_keys("legal_reasoning_snapshots")
        }
        assert snapshot_foreign_keys[("case_id",)]["referred_table"] == "cases"
        assert snapshot_foreign_keys[("case_id",)]["options"].get("ondelete") == "CASCADE"
        assert snapshot_foreign_keys[("work_unit_id",)]["referred_table"] == "work_units"
        assert snapshot_foreign_keys[("work_unit_id",)]["options"].get("ondelete") == "SET NULL"
        assert snapshot_foreign_keys[("ai_output_id",)]["referred_table"] == "ai_outputs"
        assert snapshot_foreign_keys[("ai_output_id",)]["options"].get("ondelete") == "SET NULL"

        fact_link_foreign_keys = {
            tuple(item["constrained_columns"]): item
            for item in inspector.get_foreign_keys("reasoning_fact_links")
        }
        assert fact_link_foreign_keys[("fact_id",)]["referred_table"] == "case_facts"
        assert fact_link_foreign_keys[("fact_id",)]["options"].get("ondelete") == "SET NULL"
        assert fact_link_foreign_keys[("element_id",)]["options"].get("ondelete") == "CASCADE"

        foreign_keys = inspector.get_foreign_keys("fact_sources")
        by_column = {tuple(item["constrained_columns"]): item for item in foreign_keys}
        assert by_column[("fact_id",)]["referred_table"] == "case_facts"
        assert by_column[("document_id",)]["referred_table"] == "documents"
        assert by_column[("fact_id",)]["options"].get("ondelete") == "CASCADE"
        assert by_column[("document_id",)]["options"].get("ondelete") == "CASCADE"

        redaction_foreign_keys = inspector.get_foreign_keys("redaction_records")
        redaction_by_column = {
            tuple(item["constrained_columns"]): item for item in redaction_foreign_keys
        }
        assert redaction_by_column[("case_id",)]["referred_table"] == "cases"
        assert redaction_by_column[("document_id",)]["referred_table"] == "documents"
        assert redaction_by_column[("case_id",)]["options"].get("ondelete") == "CASCADE"
        assert redaction_by_column[("document_id",)]["options"].get("ondelete") == "CASCADE"

        expected_work_unit_foreign_keys = (
            ("ai_outputs", "work_unit_id"),
            ("decision_traces", "work_unit_id"),
            ("legal_memories", "source_work_unit_id"),
        )
        for table_name, column_name in expected_work_unit_foreign_keys:
            table_foreign_keys = inspector.get_foreign_keys(table_name)
            matching = [
                item for item in table_foreign_keys if item["constrained_columns"] == [column_name]
            ]
            assert len(matching) == 1
            assert matching[0]["referred_table"] == "work_units"

        with engine.connect() as connection:
            assert (
                connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                == HEAD_REVISION
            )
            revision_length = connection.execute(
                text(
                    "SELECT character_maximum_length FROM information_schema.columns "
                    "WHERE table_schema = current_schema() "
                    "AND table_name = 'alembic_version' AND column_name = 'version_num'"
                )
            ).scalar_one()
            assert revision_length is not None and revision_length >= len(HEAD_REVISION)
    finally:
        engine.dispose()


def test_fresh_postgres_upgrade_head() -> None:
    with temporary_postgres_database() as database_url:
        run_alembic(database_url, "upgrade", "head")
        assert_postgres_head_structure(database_url)


def test_postgres_0011_upgrade_and_0012_downgrade() -> None:
    with temporary_postgres_database() as database_url:
        run_alembic(database_url, "upgrade", "0011_issue_quality")
        engine = create_engine(database_url)
        try:
            assert REASONING_TABLES.isdisjoint(inspect(engine).get_table_names())
        finally:
            engine.dispose()

        run_alembic(database_url, "upgrade", HEAD_REVISION)
        engine = create_engine(database_url)
        try:
            assert set(inspect(engine).get_table_names()) >= REASONING_TABLES
        finally:
            engine.dispose()

        run_alembic(database_url, "downgrade", "0011_issue_quality")
        engine = create_engine(database_url)
        try:
            inspector = inspect(engine)
            assert REASONING_TABLES.isdisjoint(inspector.get_table_names())
            assert {"claims", "defenses", "procedural_posture"} <= {
                item["name"] for item in inspector.get_columns("cases")
            }
        finally:
            engine.dispose()


def test_existing_postgres_upgrade_regression_and_downgrade(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with temporary_postgres_database() as database_url:
        seed_unversioned_mvp1_database(database_url)
        run_alembic(database_url, "stamp", "0001_baseline")
        run_alembic(database_url, "upgrade", "head")
        assert_postgres_head_structure(database_url)

        engine = create_engine(database_url)
        try:
            with engine.connect() as connection:
                documents = (
                    connection.execute(
                        text(
                            "SELECT id, original_filename, mime_type, processing_status, storage_provider, updated_at, "
                            "file_size, checksum, storage_key FROM documents ORDER BY id"
                        )
                    )
                    .mappings()
                    .all()
                )
                assert documents[0]["original_filename"] == "材料.pdf"
                assert documents[0]["mime_type"] == "application/pdf"
                assert documents[0]["processing_status"] == "ready"
                assert (
                    documents[1]["mime_type"]
                    == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                )
                assert documents[1]["processing_status"] == "uploaded"
                assert documents[2]["mime_type"] == "text/plain"
                assert documents[2]["processing_status"] == "ready"
                assert all(item["storage_provider"] == "legacy_local" for item in documents)
                assert (
                    documents[0]["updated_at"]
                    == connection.execute(
                        text("SELECT uploaded_at FROM documents WHERE id = 1")
                    ).scalar_one()
                )
                assert all(item["file_size"] is None for item in documents)
                assert all(item["checksum"] is None for item in documents)
                assert all(item["storage_key"] is None for item in documents)
                assert (
                    connection.execute(text("SELECT count(*) FROM cases WHERE id = 1")).scalar_one()
                    == 1
                )
                assert (
                    connection.execute(
                        text("SELECT count(*) FROM case_facts WHERE id = 1")
                    ).scalar_one()
                    == 1
                )
                assert (
                    connection.execute(
                        text("SELECT count(*) FROM case_issues WHERE id = 1")
                    ).scalar_one()
                    == 1
                )
                assert (
                    connection.execute(
                        text("SELECT count(*) FROM ai_outputs WHERE id = 1")
                    ).scalar_one()
                    == 1
                )
                assert (
                    connection.execute(
                        text("SELECT count(*) FROM decision_traces WHERE id = 1")
                    ).scalar_one()
                    == 1
                )

            run_mvp1_regression(engine, monkeypatch)
        finally:
            engine.dispose()

        run_alembic(database_url, "downgrade", "0001_baseline")
        downgraded_engine = create_engine(database_url)
        try:
            inspector = inspect(downgraded_engine)
            assert {"case_dossiers", "counsel_issue_sets"}.isdisjoint(inspector.get_table_names())
            assert "fact_sources" not in inspector.get_table_names()
            assert "redaction_records" not in inspector.get_table_names()
            assert "redaction_items" not in inspector.get_table_names()
            assert DOCUMENT_COLUMNS.isdisjoint(
                {item["name"] for item in inspector.get_columns("documents")}
            )
            assert "analysis_version" not in {
                item["name"] for item in inspector.get_columns("cases")
            }
            assert "analysis_version" not in {
                item["name"] for item in inspector.get_columns("ai_outputs")
            }
            assert "report_version" not in {item["name"] for item in inspector.get_columns("cases")}
            assert "report_digest" not in {item["name"] for item in inspector.get_columns("cases")}
            assert "report_version" not in {
                item["name"] for item in inspector.get_columns("ai_outputs")
            }
            for table_name, column_name in (
                ("ai_outputs", "work_unit_id"),
                ("decision_traces", "work_unit_id"),
                ("legal_memories", "source_work_unit_id"),
            ):
                assert not any(
                    item["constrained_columns"] == [column_name]
                    for item in inspector.get_foreign_keys(table_name)
                )
            with downgraded_engine.connect() as connection:
                assert (
                    connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
                    == "0001_baseline"
                )
                assert (
                    connection.execute(text("SELECT title FROM cases WHERE id = 1")).scalar_one()
                    == "旧案件"
                )
                # All three original documents plus the newly materialized case facts.
                assert connection.execute(
                    text("SELECT id FROM documents WHERE case_id = 1 ORDER BY id")
                ).scalars().all() == [1, 2, 3]
                assert (
                    connection.execute(
                        text("SELECT count(*) FROM documents WHERE case_id <> 1")
                    ).scalar_one()
                    == 1
                )
                assert connection.execute(text("SELECT count(*) FROM case_facts")).scalar_one() >= 1
                assert (
                    connection.execute(text("SELECT count(*) FROM case_issues")).scalar_one() >= 1
                )
                assert connection.execute(text("SELECT count(*) FROM ai_outputs")).scalar_one() >= 1
                assert (
                    connection.execute(text("SELECT count(*) FROM decision_traces")).scalar_one()
                    >= 1
                )
        finally:
            downgraded_engine.dispose()


def run_mvp1_regression(engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_LOCAL_AI_FALLBACK", "true")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    from app import models, schemas
    from app.api import analyses as analyses_api
    from app.api import facts as facts_api
    from app.api import issues as issues_api
    from app.api.dossier import LearningConsent, LearningLabel
    from app.services import document_intake, dossier, redaction_review
    from app.services.analyses.generation import run_ai_legal_analysis
    from app.services.current_versions import current_facts, current_issues
    from app.services.facts.extraction import run_ai_fact_extraction
    from app.services.issues.identification import run_ai_issue_identification
    from app.services.reports.generation import generate_legal_report
    from tests.legal_research_helpers import publish_research

    session = sessionmaker(bind=engine)()
    try:
        old_case = session.get(models.Case, 1)
        assert old_case is not None and old_case.title == "旧案件"

        case = models.Case(
            title="Sprint 1A.5 回归案件",
            claimant="王某",
            employer="测试公司",
            case_type="劳动仲裁",
            workflow_mode="ai_case",
            raw_facts="王某于2025年1月入职测试公司。2026年6月公司解除劳动合同，双方对解除理由和补偿发生争议。",
        )
        session.add(case)
        session.flush()
        fact_unit = models.WorkUnit(
            case_id=case.id,
            code="fact_extraction",
            title="事实提取",
            sequence=1,
            status="待处理",
        )
        session.add(fact_unit)
        session.flush()

        # A legacy hand-entered case must pass redaction review before extraction.
        run_ai_fact_extraction(session, case, fact_unit)
        session.commit()
        assert fact_unit.status == "待处理"
        assert "NO_CONFIRMED_REDACTION" in fact_unit.output_json
        assert not session.query(models.AIOutput).filter_by(case_id=case.id).count()
        document = document_intake.materialize_case_facts(session, case)
        redaction = session.query(models.RedactionRecord).filter_by(document_id=document.id).one()
        redaction_review.quick_apply_redaction(session, redaction)
        memory = dossier.build(session, case.id, "empty")
        asked = dossier.ask(session, case.id, memory["revision"], "解除劳动合同")
        assert asked["turns"][-1]["hits"][0]["document_id"] == document.id
        assert dossier.state(session, case.id) == asked
        reviewed = dossier.collaborate(session, case.id, asked["revision"], "解除劳动合同", "local")
        report = reviewed["agent_reports"][-1]
        assert report["findings"][0]["refs"][0]["document_id"] == document.id
        assert dossier.state(session, case.id) == reviewed
        enabled = dossier.learn(
            session,
            case.id,
            "consent",
            LearningConsent(revision=reviewed["revision"], enabled=True, confirmed=True),
        )
        labeled = dossier.learn(
            session,
            case.id,
            "label",
            LearningLabel(
                revision=enabled["revision"], report_index=0, finding_index=0, label="accept"
            ),
        )
        assert labeled["learning"]["positive"] == 1 and dossier.state(session, case.id) == labeled

        run_ai_fact_extraction(session, case, fact_unit)
        session.commit()
        assert fact_unit.status == "待人工复核"
        assert (
            session.query(models.AIOutput)
            .filter_by(case_id=case.id, output_type="fact_extraction")
            .count()
            == 1
        )

        draft_fact_version = case.fact_version
        facts_api.confirm_all_facts(
            case.id, schemas.BatchReview(reason="回归测试批量确认事实"), session
        )
        session.refresh(case)
        assert case.fact_version == draft_fact_version
        facts_api.publish_facts(
            case.id,
            schemas.FactPublishRequest(
                operation_id="postgres-regression-facts-publish",
                reason="回归测试发布事实集",
            ),
            session,
        )
        session.refresh(case)
        assert case.fact_version == draft_fact_version + 1
        stale = dossier.state(session, case.id)
        assert stale["status"] == "stale" and not stale["agent_reports"]
        assert stale["learning"]["enabled"] and not stale["learning"]["positive"]
        cleared = dossier.learn(
            session,
            case.id,
            "consent",
            LearningConsent(revision=stale["revision"], enabled=False, confirmed=True),
        )
        assert not cleared["learning"]["enabled"]
        assert all(item.status in {"已确认", "已驳回"} for item in current_facts(session, case))

        issue_unit = (
            session.query(models.WorkUnit)
            .filter_by(case_id=case.id, code="issue_identification")
            .one()
        )
        run_ai_issue_identification(session, case, issue_unit)
        session.commit()
        draft_issue_version = case.issue_version
        issues_api.confirm_all_issues(
            case.id, schemas.BatchReview(reason="回归测试批量确认争点"), session
        )
        session.refresh(case)
        assert case.issue_version == draft_issue_version
        issues_api.publish_issues(
            case.id,
            schemas.IssuePublishRequest(
                operation_id="postgres-regression-issues-publish",
                reason="回归测试发布争点集",
            ),
            session,
        )
        session.refresh(case)
        assert case.issue_version == draft_issue_version + 1
        assert all(item.status == "人工确认" for item in current_issues(session, case))

        # The current analysis workflow requires reviewed, published sources.
        publish_research(session, case, operation_prefix="pg-migration")
        analysis_units = (
            session.query(models.WorkUnit)
            .filter(
                models.WorkUnit.case_id == case.id,
                models.WorkUnit.code.like("legal_analysis:%"),
            )
            .order_by(models.WorkUnit.id)
            .all()
        )
        assert analysis_units
        for index, unit in enumerate(analysis_units):
            run_ai_legal_analysis(session, case, unit)
            session.commit()
            if index == 0:
                run_ai_legal_analysis(session, case, unit)
                session.commit()
                versions = [
                    item.version
                    for item in session.query(models.AIOutput)
                    .filter_by(
                        case_id=case.id,
                        work_unit_id=unit.id,
                        output_type="legal_analysis",
                    )
                    .order_by(models.AIOutput.version)
                    .all()
                ]
                assert versions == [1, 2]
            current_output = session.get(models.AIOutput, unit.ai_output_id)
            analyses_api.review_ai_output(
                current_output.id,
                schemas.AIReview(action="接受", reason="回归测试人工批准"),
                session,
            )

        analysis_ids = [
            session.get(models.WorkUnit, unit.id).ai_output_id for unit in analysis_units
        ]
        analyses_api.publish_analyses(
            case.id,
            schemas.AnalysisPublishRequest(
                analysis_ids=analysis_ids,
                operation_id="postgres-regression-analyses-publish",
                reason="回归测试发布分析集",
            ),
            session,
        )
        session.refresh(case)
        report = generate_legal_report(session, case)
        session.commit()
        analyses_api.review_ai_output(
            report.id,
            schemas.AIReview(action="接受", reason="回归测试确认报告"),
            session,
        )
        from app.services.versioning import publish_report_version

        publish_report_version(
            session,
            case.id,
            report_id=report.id,
            reason="回归测试发布报告",
            source="postgres_regression",
            operation_id="postgres-regression-report-publish",
        )
        session.commit()
        session.refresh(case)
        session.refresh(report)
        assert report.output_type == "legal_report"
        assert report.fact_version == case.fact_version
        assert report.issue_version == case.issue_version
        assert report.analysis_version == case.analysis_version
        assert report.report_version == case.report_version
        assert case.report_digest
        assert report.title == "法律分析报告"
        assert "法律意见书" in report.content
        assert (
            session.query(models.DecisionTrace)
            .filter(models.DecisionTrace.case_id == case.id)
            .count()
            > 0
        )
        assert session.query(models.AIOutput).filter_by(
            case_id=case.id, review_status="已接受"
        ).count() >= len(analysis_units)
    finally:
        session.close()
