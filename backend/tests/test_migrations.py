from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
HEAD_REVISION = "0030_case_ids"


def test_head_revision_fits_widened_alembic_version_column() -> None:
    assert len(HEAD_REVISION) <= 64


REASONING_TABLES = {
    "legal_reasoning_snapshots",
    "reasoning_claims",
    "reasoning_elements",
    "reasoning_fact_links",
    "reasoning_issue_nodes",
}


def alembic_executable() -> list[str]:
    executable_name = "alembic.exe" if os.name == "nt" else "alembic"
    virtualenv_command = Path(sys.executable).with_name(executable_name)
    if virtualenv_command.exists():
        return [str(virtualenv_command)]
    return [sys.executable, "-m", "alembic"]


def run_alembic(database_path: Path, *arguments: str) -> None:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["DATABASE_URL"] = f"sqlite:///{database_path}"
    subprocess.run(
        [*alembic_executable(), "-c", str(BACKEND_DIR / "alembic.ini"), *arguments],
        cwd=BACKEND_DIR,
        env=env,
        check=True,
        capture_output=True,
        encoding="utf-8",
    )


def columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def indexes(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA index_list({table})")}


def test_fresh_sqlite_upgrade_head(tmp_path: Path) -> None:
    database_path = tmp_path / "fresh.db"
    run_alembic(database_path, "upgrade", "head")

    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {
            "cases",
            "documents",
            "case_facts",
            "case_issues",
            "ai_outputs",
            "fact_sources",
            "redaction_records",
            "redaction_items",
            "evidence_artifacts",
            "pocket_handoffs",
            "pocket_advice",
            "pocket_files",
            "research_decisions",
            "repository_history_sources",
            "counsel_holds",
            "counsel_releases",
            "counsel_release_events",
        } <= tables
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == HEAD_REVISION
        )
        assert {
            "original_filename",
            "mime_type",
            "file_size",
            "checksum",
            "storage_provider",
            "storage_key",
            "processing_status",
            "extraction_error",
            "updated_at",
        } <= columns(connection, "documents")
        assert {
            "ix_documents_case_id",
            "ix_documents_checksum",
            "ix_documents_processing_status",
        } <= indexes(connection, "documents")
        assert {"ix_fact_sources_fact_id", "ix_fact_sources_document_id"} <= indexes(
            connection, "fact_sources"
        )
        assert {
            "ix_redaction_records_case_id",
            "ix_redaction_records_document_id",
            "ix_redaction_records_source_checksum",
        } <= indexes(connection, "redaction_records")
        assert {"ix_redaction_items_redaction_id"} <= indexes(connection, "redaction_items")
        assert {
            "detection_mode",
            "policy",
            "error_code",
            "error_message",
            "source_material_version",
        } <= columns(connection, "redaction_records")
        assert {
            "canonical_entity_id",
            "risk_level",
            "detection_method",
            "requires_confirmation",
        } <= columns(connection, "redaction_items")
        assert {
            "ix_redaction_records_case_status",
            "ix_redaction_records_case_source_material_version",
        } <= indexes(connection, "redaction_records")
        assert {
            "ix_redaction_items_canonical_entity_id",
            "ix_redaction_items_redaction_risk",
        } <= indexes(connection, "redaction_items")
        assert "analysis_version" in columns(connection, "cases")
        assert {"deleted_at", "deleted_from_status"} <= columns(connection, "cases")
        assert {"claims", "defenses", "procedural_posture"} <= columns(connection, "cases")
        assert {"issue_type", "elements_json", "burden_of_proof_json"} <= columns(
            connection, "case_issues"
        )
        assert "ix_cases_deleted_at" in indexes(connection, "cases")
        assert "analysis_version" in columns(connection, "ai_outputs")
        assert {"report_version", "report_digest"} <= columns(connection, "cases")
        assert "report_version" in columns(connection, "ai_outputs")
        retrieval_tables = {
            "case_retrieval_runs",
            "case_search_queries",
            "judicial_case_records",
            "issue_case_citations",
        }
        assert retrieval_tables <= tables
        assert {"legal_support_plans", "legal_support_slots"} <= tables
        assert {
            "support_slot_id",
            "support_slot_key_snapshot",
            "support_slot_title_snapshot",
            "ranking_status",
            "ranking_prompt_version",
            "ranking_input_digest",
            "ranking_output_digest",
        } <= columns(connection, "legal_search_queries")
        assert {
            "ai_rank",
            "ai_relevance",
            "ai_reasoning",
            "ai_support_direction",
            "ai_limitations",
            "ai_related_fact_ids_json",
            "ai_recommendation_version",
            "ai_recommendation_digest",
        } <= columns(connection, "issue_legal_citations")
        assert {
            "ix_legal_support_plans_case_issue",
            "ix_legal_support_plans_run_review",
        } <= indexes(connection, "legal_support_plans")
        assert {
            "ix_legal_support_slots_case_issue",
            "ix_legal_support_slots_plan_required",
        } <= indexes(connection, "legal_support_slots")
        assert {
            "redaction_digest",
            "redaction_references_json",
            "legal_research_run_id",
            "legal_research_published_version",
            "legal_research_digest",
            "retrieval_digest",
        } <= columns(connection, "case_retrieval_runs")
        assert {
            "ix_case_retrieval_runs_case_status",
            "ix_case_retrieval_runs_case_published_version",
        } <= indexes(connection, "case_retrieval_runs")
        assert {
            "ix_case_search_queries_run_status",
            "ix_case_search_queries_case_issue",
        } <= indexes(connection, "case_search_queries")
        assert {
            "ix_judicial_case_records_case_provider",
            "ix_judicial_case_records_case_validation",
        } <= indexes(connection, "judicial_case_records")
        assert {
            "ix_issue_case_citations_case_issue",
            "ix_issue_case_citations_query_selection",
        } <= indexes(connection, "issue_case_citations")
        assert tables >= REASONING_TABLES
        assert {
            "case_id",
            "work_unit_id",
            "ai_output_id",
            "engine_code",
            "framework_code",
            "classification_code",
            "classification_confidence",
            "classification_json",
            "generation_version",
            "adopted_version",
            "status",
            "phase",
            "material_version",
            "fact_version",
            "source_issue_version",
            "material_digest",
            "redaction_digest",
            "redaction_references_json",
            "intake_digest",
            "input_hash",
            "output_digest",
            "projection_digest",
            "methodology_version",
            "prompt_version",
            "engine_version",
            "stale_reason",
            "error_code",
            "error_message",
            "adopted_at",
        } <= columns(connection, "legal_reasoning_snapshots")
        assert {
            "ix_legal_reasoning_snapshots_case_status",
            "ix_legal_reasoning_snapshots_case_adopted",
            "ix_legal_reasoning_snapshots_case_input_hash",
            "ix_legal_reasoning_snapshots_work_unit",
        } <= indexes(connection, "legal_reasoning_snapshots")
        assert {
            "ix_reasoning_claims_case_snapshot",
            "ix_reasoning_claims_snapshot_review",
            "ix_reasoning_claims_case_type",
        } <= indexes(connection, "reasoning_claims")
        assert {
            "ix_reasoning_elements_snapshot",
            "ix_reasoning_elements_claim_sort",
            "ix_reasoning_elements_case_assessment",
            "ix_reasoning_elements_snapshot_review",
        } <= indexes(connection, "reasoning_elements")
        assert {
            "ix_reasoning_fact_links_snapshot",
            "ix_reasoning_fact_links_element",
            "ix_reasoning_fact_links_fact",
            "ix_reasoning_fact_links_case_fact_version",
        } <= indexes(connection, "reasoning_fact_links")
        assert {
            "ix_reasoning_issue_nodes_snapshot_parent",
            "ix_reasoning_issue_nodes_case_review",
            "ix_reasoning_issue_nodes_claim_sort",
            "ix_reasoning_issue_nodes_projected_issue",
        } <= indexes(connection, "reasoning_issue_nodes")


def test_upgrade_0021_and_rollback_preserve_previous_data(tmp_path: Path) -> None:
    from contextlib import closing

    path = tmp_path / "p4.db"
    prior = "0021_issue_research"
    run_alembic(path, "upgrade", prior)
    with closing(sqlite3.connect(path)) as db, db:
        assert not columns(db, "repository_history_sources")
        db.execute("INSERT INTO cases (id, title, claimant, employer) VALUES (7, 'P4', '甲', '乙')")
        db.execute(
            """INSERT INTO research_decisions
            (id,case_id,issue_id,source_id,previous,created_at,snapshot,sha256)
            VALUES (1,7,8,'sw-9',0,CURRENT_TIMESTAMP,'{}',?)""",
            ("d" * 64,),
        )
    for action, version in (("upgrade", "head"), ("downgrade", prior), ("upgrade", "head")):
        run_alembic(path, action, version)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT title FROM cases WHERE id=7").fetchone() == ("P4",)
            assert db.execute("SELECT source_id FROM research_decisions").fetchone() == ("sw-9",)
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
                HEAD_REVISION if action == "upgrade" else prior,
            )
            if action == "upgrade":
                table = db.execute("PRAGMA table_info(repository_history_sources)").fetchall()
                assert [(row[1], row[5]) for row in table] == [
                    ("artifact_id", 1),
                    ("digest", 2),
                    ("data", 0),
                ]
                fk = db.execute("PRAGMA foreign_key_list(repository_history_sources)").fetchone()
                assert fk[2:5] == ("evidence_artifacts", "artifact_id", "id") and fk[6] == "CASCADE"
            else:
                assert not columns(db, "repository_history_sources")


def test_counsel_records_migrate_and_rollback_preserving_p5(tmp_path: Path) -> None:
    from contextlib import closing
    from hashlib import sha256

    from sqlalchemy.orm import Session

    from app import models
    from app.services.startup_checks import verify_database_revision

    path = tmp_path / "p5.db"
    prior = "0022_history_sources"
    tables = ("counsel_holds", "counsel_releases", "counsel_release_events")
    run_alembic(path, "upgrade", prior)
    raw = b"retained P5"
    checksum = sha256(raw).hexdigest()
    engine = create_engine(f"sqlite:///{path}")
    try:
        with pytest.raises(RuntimeError, match=prior):
            verify_database_revision(engine)
        with Session(engine) as db:
            db.add(models.Case(id=7, title="P5", claimant="甲", employer="乙"))
            db.flush()
            db.add(models.CounselDraft(case_id=7, title="旧稿", snapshot="{}", sha256="d" * 64))
            db.add(
                models.EvidenceArtifact(
                    id=2,
                    case_id=7,
                    engine="repository-history-v1",
                    source_type="case_material",
                    artifact_type="comparison",
                    storage_policy="local_case_store",
                    source_sha256=checksum,
                    derived_sha256="c" * 64,
                )
            )
            db.flush()
            db.add(models.RepositoryHistorySource(artifact_id=2, digest=checksum, data=raw))
            db.commit()
    finally:
        engine.dispose()

    for action, version in (("upgrade", "head"), ("downgrade", prior), ("upgrade", "head")):
        run_alembic(path, action, version)
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (
                HEAD_REVISION if action == "upgrade" else prior,
            )
            assert db.execute("SELECT id,title FROM cases").fetchall() == [(7, "P5")]
            assert db.execute("SELECT case_id,title FROM counsel_drafts").fetchall() == [
                (7, "旧稿")
            ]
            assert db.execute("SELECT * FROM repository_history_sources").fetchall() == [
                (2, checksum, raw)
            ]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()
            if action == "downgrade":
                assert all(not columns(db, name) for name in tables)
                continue
            for name in tables:
                info = list(db.execute(f"PRAGMA table_info({name})"))
                assert all(row[3] for row in info)
                assert {"id", "case_id", "snapshot", "sha256", "created_at"} <= columns(db, name)
                assert f"ix_{name}_case_id" in indexes(db, name)
                refs = {
                    row[3]: (row[2], row[6])
                    for row in db.execute(f"PRAGMA foreign_key_list({name})")
                }
                assert refs["case_id"] == ("cases", "CASCADE")
                if name == "counsel_release_events":
                    assert refs["release_id"] == ("counsel_releases", "CASCADE")
                    assert "previous_id" in columns(db, name)
                    assert f"ix_{name}_release_id" in indexes(db, name)
                    assert ["release_id", "previous_id"] in [
                        [x[2] for x in db.execute(f"PRAGMA index_info({index})")]
                        for _, index, unique, *_ in db.execute(f"PRAGMA index_list({name})")
                        if unique
                    ]
                else:
                    assert "title" in columns(db, name)
            assert "ix_counsel_releases_docx_sha256" in indexes(db, "counsel_releases")


def test_sqlite_0008_upgrade_and_0009_downgrade(tmp_path: Path) -> None:
    database_path = tmp_path / "legal-research-cycle.db"
    research_tables = {
        "legal_research_runs",
        "legal_search_queries",
        "legal_source_records",
        "issue_legal_citations",
    }
    run_alembic(database_path, "upgrade", "0007_redaction_metadata")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert research_tables.isdisjoint(tables)

    run_alembic(database_path, "upgrade", "0008_legal_research")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert research_tables <= tables
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0008_legal_research"
        )
        assert "necessary_amounts_json" in columns(connection, "legal_search_queries")
        assert {
            "ix_legal_research_runs_case_status",
            "ix_legal_research_runs_case_published_version",
        } <= indexes(connection, "legal_research_runs")
        assert {
            "ix_legal_search_queries_run_status",
            "ix_legal_search_queries_case_issue",
        } <= indexes(connection, "legal_search_queries")
        assert {
            "ix_legal_source_records_case_identity",
            "ix_legal_source_records_case_validation",
        } <= indexes(connection, "legal_source_records")
        assert {
            "ix_issue_legal_citations_case_issue",
            "ix_issue_legal_citations_query_selection",
        } <= indexes(connection, "issue_legal_citations")
        table_sql = "\n".join(
            connection.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name IN "
                "('legal_research_runs','legal_search_queries','legal_source_records','issue_legal_citations')"
            ).fetchall()[index][0]
            for index in range(4)
        )
        assert "ck_legal_research_runs_status" in table_sql
        assert "ck_legal_search_queries_revision_positive" in table_sql
        assert "ck_legal_source_records_content_hash_nonempty" in table_sql
        assert "ck_issue_legal_citations_selection_status" in table_sql
        issue_foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(issue_legal_citations)"
        ).fetchall()
        assert {row[2]: row[6] for row in issue_foreign_keys} == {
            "legal_source_records": "CASCADE",
            "legal_search_queries": "CASCADE",
            "case_issues": "SET NULL",
            "cases": "CASCADE",
        }

    run_alembic(database_path, "upgrade", "0009_case_retrieval")
    with sqlite3.connect(database_path) as connection:
        retrieval_tables = {
            "case_retrieval_runs",
            "case_search_queries",
            "judicial_case_records",
            "issue_case_citations",
        }
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert retrieval_tables <= tables
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0009_case_retrieval"
        )
        assert {
            "id",
            "case_id",
            "work_unit_id",
            "generation_version",
            "published_version",
            "status",
            "phase",
            "material_version",
            "fact_version",
            "issue_version",
            "redaction_digest",
            "redaction_references_json",
            "legal_research_run_id",
            "legal_research_published_version",
            "legal_research_digest",
            "input_hash",
            "query_set_digest",
            "retrieval_digest",
            "stale_reason",
            "error_code",
            "error_message",
            "created_at",
            "updated_at",
            "published_at",
        } <= columns(connection, "case_retrieval_runs")
        assert {
            "jurisdiction",
            "case_type",
            "cause_of_action",
            "abstract_facts_json",
            "legal_relationships_json",
            "procedural_posture",
            "court_levels_json",
            "date_range_json",
            "legal_anchor_citation_ids_json",
            "base_terms_json",
            "ai_suggested_terms_json",
            "confirmed_terms_json",
            "query_hash",
            "status",
            "result_status",
            "result_count",
            "no_results_confirmed_at",
        } <= columns(connection, "case_search_queries")
        assert {
            "provider",
            "provider_record_id",
            "case_name",
            "case_number",
            "court_name",
            "judgment_date",
            "outcome",
            "content_kind",
            "validation_status",
            "source_identity_hash",
            "content_hash",
        } <= columns(connection, "judicial_case_records")
        assert {
            "provider_rank",
            "ranking_model_version",
            "ranking_features_json",
            "ranking_digest",
            "selection_status",
            "legal_treatment",
            "similarity_notes",
            "difference_notes",
            "applicability_limits",
        } <= columns(connection, "issue_case_citations")
        table_sql = "\n".join(
            row[0] or ""
            for row in connection.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name IN "
                "('case_retrieval_runs','case_search_queries','judicial_case_records','issue_case_citations')"
            )
        )
        assert "ck_case_retrieval_runs_status" in table_sql
        assert "ck_case_search_queries_result_status" in table_sql
        assert "ck_judicial_case_records_validation_status" in table_sql
        assert "ck_issue_case_citations_legal_treatment" in table_sql

    run_alembic(database_path, "downgrade", "0007_redaction_metadata")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert research_tables.isdisjoint(tables)
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0007_redaction_metadata"
        )

    run_alembic(database_path, "upgrade", "0009_case_retrieval")
    run_alembic(database_path, "downgrade", "0008_legal_research")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert {
            "case_retrieval_runs",
            "case_search_queries",
            "judicial_case_records",
            "issue_case_citations",
        }.isdisjoint(tables)
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0008_legal_research"
        )


def test_sqlite_0009_upgrade_and_0010_downgrade(tmp_path: Path) -> None:
    database_path = tmp_path / "case-lifecycle.db"
    run_alembic(database_path, "upgrade", "0009_case_retrieval")
    with sqlite3.connect(database_path) as connection:
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0009_case_retrieval"
        )
        assert "deleted_at" not in columns(connection, "cases")

    run_alembic(database_path, "upgrade", "0010_case_lifecycle")
    with sqlite3.connect(database_path) as connection:
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0010_case_lifecycle"
        )
        assert {"deleted_at", "deleted_from_status"} <= columns(connection, "cases")
        assert "ix_cases_deleted_at" in indexes(connection, "cases")

    run_alembic(database_path, "upgrade", "0011_issue_quality")
    with sqlite3.connect(database_path) as connection:
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0011_issue_quality"
        )
        assert {"claims", "defenses", "procedural_posture"} <= columns(connection, "cases")
        assert {"issue_type", "elements_json", "burden_of_proof_json"} <= columns(
            connection, "case_issues"
        )

    run_alembic(database_path, "downgrade", "0009_case_retrieval")
    with sqlite3.connect(database_path) as connection:
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0009_case_retrieval"
        )
        assert "deleted_at" not in columns(connection, "cases")


def test_sqlite_0011_upgrade_and_0012_downgrade(tmp_path: Path) -> None:
    database_path = tmp_path / "legal-reasoning-cycle.db"
    run_alembic(database_path, "upgrade", "0011_issue_quality")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert REASONING_TABLES.isdisjoint(tables)
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0011_issue_quality"
        )

    run_alembic(database_path, "upgrade", "0012_legal_reasoning_engine")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert tables >= REASONING_TABLES
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0012_legal_reasoning_engine"
        )
        table_sql = "\n".join(
            row[0] or ""
            for row in connection.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name IN "
                "('legal_reasoning_snapshots','reasoning_claims','reasoning_elements',"
                "'reasoning_fact_links','reasoning_issue_nodes')"
            )
        )
        assert "ck_legal_reasoning_snapshots_confidence_range" in table_sql
        assert "ck_reasoning_claims_claim_type" in table_sql
        assert "ck_reasoning_elements_assessment" in table_sql
        assert "ck_reasoning_fact_links_relation_type" in table_sql
        assert "ck_reasoning_issue_nodes_review_status" in table_sql
        snapshot_foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(legal_reasoning_snapshots)"
        ).fetchall()
        assert {row[2]: row[6] for row in snapshot_foreign_keys} == {
            "ai_outputs": "SET NULL",
            "work_units": "SET NULL",
            "cases": "CASCADE",
        }
        fact_link_foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(reasoning_fact_links)"
        ).fetchall()
        assert {row[2]: row[6] for row in fact_link_foreign_keys} == {
            "case_facts": "SET NULL",
            "reasoning_elements": "CASCADE",
            "reasoning_claims": "CASCADE",
            "cases": "CASCADE",
            "legal_reasoning_snapshots": "CASCADE",
        }

    run_alembic(database_path, "downgrade", "0011_issue_quality")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert REASONING_TABLES.isdisjoint(tables)
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == "0011_issue_quality"
        )
        assert {"claims", "defenses", "procedural_posture"} <= columns(connection, "cases")
        assert {"issue_type", "elements_json", "burden_of_proof_json"} <= columns(
            connection, "case_issues"
        )

    run_alembic(database_path, "upgrade", "head")
    with sqlite3.connect(database_path) as connection:
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == HEAD_REVISION
        )
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert tables >= REASONING_TABLES


def test_existing_sqlite_upgrade_backfills_and_preserves_mvp1_data(tmp_path: Path) -> None:
    database_path = tmp_path / "existing.db"
    run_alembic(database_path, "upgrade", "0001_baseline")

    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO cases (id, title, claimant, employer, fact_version, issue_version) VALUES (1, ?, ?, ?, 2, 3)",
            ("旧案件", "张某", "某公司"),
        )
        connection.execute(
            "INSERT INTO documents (id, case_id, filename, file_type, raw_text, uploaded_at) VALUES (1, 1, ?, ?, ?, ?)",
            ("材料.pdf", "pdf", "已有解析文本", "2026-07-01 10:00:00"),
        )
        connection.execute(
            "INSERT INTO documents (id, case_id, filename, file_type, raw_text, uploaded_at) VALUES (2, 1, ?, ?, ?, ?)",
            ("空材料.docx", "docx", "", "2026-07-02 11:00:00"),
        )
        connection.execute(
            "INSERT INTO documents (id, case_id, filename, file_type, raw_text, uploaded_at) VALUES (3, 1, ?, ?, ?, ?)",
            ("陈述.txt", "txt", "陈述内容", "2026-07-03 12:00:00"),
        )
        connection.execute(
            "INSERT INTO case_facts (id, case_id, ai_fact, fact_version) VALUES (1, 1, ?, 2)",
            ("既有事实",),
        )
        connection.execute(
            "INSERT INTO case_issues (id, case_id, title, issue_version) VALUES (1, 1, ?, 3)",
            ("既有争点",),
        )
        connection.execute(
            "INSERT INTO ai_outputs (id, case_id, output_type, title, content, fact_version, issue_version) VALUES (1, 1, ?, ?, ?, 2, 3)",
            ("legal_analysis", "既有分析", "分析内容"),
        )
        connection.execute(
            "INSERT INTO decision_traces (id, case_id, ai_output_id, ai_suggestion, human_revision, revision_reason, action, object_type) "
            "VALUES (1, 1, 1, ?, ?, ?, ?, ?)",
            ("AI 原始结论", "人工确认结论", "旧库复核记录", "接受", "AI输出"),
        )
        connection.commit()

    run_alembic(database_path, "upgrade", "0006_report_version_lineage")
    with sqlite3.connect(database_path) as connection:
        connection.execute(
            "INSERT INTO redaction_records "
            "(id, case_id, document_id, source_checksum, version, status, redacted_text, analysis_mode) "
            "VALUES (1, 1, 1, ?, 1, 'confirmed', ?, 'redacted')",
            ("a" * 64, "【自然人_001】提交了材料"),
        )
        connection.execute(
            "INSERT INTO redaction_items "
            "(id, redaction_id, entity_type, start_offset, end_offset, replacement, action, confidence, rule_code, review_status, original_fingerprint) "
            "VALUES (1, 1, '自然人姓名', 0, 2, '【自然人_001】', 'consistent_alias', 0.9, 'case_subject', '已接受', ?)",
            ("b" * 64,),
        )
        connection.commit()

    run_alembic(database_path, "upgrade", "head")

    with sqlite3.connect(database_path) as connection:
        documents = connection.execute(
            "SELECT id, original_filename, mime_type, processing_status, storage_provider, updated_at, file_size, checksum, storage_key "
            "FROM documents ORDER BY id"
        ).fetchall()
        assert documents[0][1:5] == ("材料.pdf", "application/pdf", "ready", "legacy_local")
        assert documents[1][1:5] == (
            "空材料.docx",
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "uploaded",
            "legacy_local",
        )
        assert documents[2][1:5] == ("陈述.txt", "text/plain", "ready", "legacy_local")
        assert documents[0][5].startswith("2026-07-01 10:00:00")
        assert documents[0][6:] == (None, None, None)
        assert connection.execute(
            "SELECT title, fact_version, issue_version FROM cases WHERE id = 1"
        ).fetchone() == (
            "旧案件",
            2,
            3,
        )
        assert connection.execute(
            "SELECT ai_fact, fact_version FROM case_facts WHERE id = 1"
        ).fetchone() == (
            "既有事实",
            2,
        )
        assert connection.execute(
            "SELECT title, issue_version FROM case_issues WHERE id = 1"
        ).fetchone() == (
            "既有争点",
            3,
        )
        assert connection.execute(
            "SELECT title, content FROM ai_outputs WHERE id = 1"
        ).fetchone() == (
            "既有分析",
            "分析内容",
        )
        assert (
            connection.execute("SELECT analysis_version FROM cases WHERE id = 1").fetchone()[0] == 0
        )
        assert (
            connection.execute("SELECT analysis_version FROM ai_outputs WHERE id = 1").fetchone()[0]
            == 0
        )
        assert connection.execute(
            "SELECT report_version, report_digest FROM cases WHERE id = 1"
        ).fetchone() == (0, None)
        assert (
            connection.execute("SELECT report_version FROM ai_outputs WHERE id = 1").fetchone()[0]
            == 0
        )
        assert connection.execute(
            "SELECT ai_suggestion, human_revision, revision_reason FROM decision_traces WHERE id = 1"
        ).fetchone() == ("AI 原始结论", "人工确认结论", "旧库复核记录")
        assert connection.execute(
            "SELECT detection_mode, policy, source_material_version, status, redacted_text "
            "FROM redaction_records WHERE id = 1"
        ).fetchone() == ("REGEX_ONLY", "BALANCED", 0, "confirmed", "【自然人_001】提交了材料")
        assert connection.execute(
            "SELECT canonical_entity_id, risk_level, detection_method, requires_confirmation, replacement "
            "FROM redaction_items WHERE id = 1"
        ).fetchone() == (None, "MEDIUM", "USER", 1, "【自然人_001】")

    run_alembic(database_path, "downgrade", "0001_baseline")
    with sqlite3.connect(database_path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        assert "fact_sources" not in tables
        assert "redaction_records" not in tables
        assert "redaction_items" not in tables
        assert "original_filename" not in columns(connection, "documents")
        assert "analysis_version" not in columns(connection, "cases")
        assert "analysis_version" not in columns(connection, "ai_outputs")
        assert "report_version" not in columns(connection, "cases")
        assert "report_digest" not in columns(connection, "cases")
        assert "report_version" not in columns(connection, "ai_outputs")
        assert (
            connection.execute("SELECT filename FROM documents WHERE id = 1").fetchone()[0]
            == "材料.pdf"
        )


def test_startup_revision_guard_rejects_empty_revision_and_accepts_runtime_revision(
    tmp_path: Path,
) -> None:
    from app.services.startup_checks import EXPECTED_ALEMBIC_REVISION, verify_database_revision

    empty_path = tmp_path / "empty-revision.db"
    with sqlite3.connect(empty_path) as connection:
        connection.execute(
            "CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL PRIMARY KEY)"
        )
    empty_engine = create_engine(f"sqlite:///{empty_path}")
    try:
        with pytest.raises(RuntimeError, match="<empty>"):
            verify_database_revision(empty_engine)
    finally:
        empty_engine.dispose()

    head_path = tmp_path / "head-revision.db"
    run_alembic(head_path, "upgrade", EXPECTED_ALEMBIC_REVISION)
    head_engine = create_engine(f"sqlite:///{head_path}")
    try:
        verify_database_revision(head_engine)
        with head_engine.begin() as connection:
            connection.exec_driver_sql("INSERT INTO alembic_version VALUES ('unexpected_head')")
        with pytest.raises(RuntimeError, match="unexpected_head"):
            verify_database_revision(head_engine)
    finally:
        head_engine.dispose()


def test_p7_up_down_preserves_p6(tmp_path):
    from contextlib import closing

    path = tmp_path / "p6-upgrade.db"
    tables = {"reading_runs", "reading_parts", "improvement_consents", "fact_feedback"}
    run_alembic(path, "upgrade", "0023_counsel_records")
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO cases(id,title,claimant,employer) VALUES(1,'P6','A','B')")
        db.execute(
            "INSERT INTO counsel_holds(case_id,title,created_at,snapshot,sha256) VALUES(1,'hold',CURRENT_TIMESTAMP,'saved',?)",
            ("a" * 64,),
        )
        db.commit()
    for action, target in [
        ("upgrade", "head"),
        ("downgrade", "0023_counsel_records"),
        ("upgrade", "head"),
    ]:
        run_alembic(path, action, target)
        with closing(sqlite3.connect(path)) as db:
            present = {
                r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            assert tables & present == (tables if target == "head" else set())
            assert db.execute("SELECT snapshot FROM counsel_holds").fetchall() == [("saved",)]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_p8_upgrade_rollback_preserves_reading_and_consent(tmp_path):
    from contextlib import closing

    path = tmp_path / "p7-preserved.db"
    tables = {"case_dossiers", "counsel_issue_sets"}
    run_alembic(path, "upgrade", "0025_improvement")
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO cases(id,title,claimant,employer) VALUES(1,'P7','A','B')")
        db.execute("INSERT INTO improvement_consents VALUES(1,1,?,CURRENT_TIMESTAMP)", ("b" * 32,))
        db.execute(
            """INSERT INTO reading_runs(id,case_id,unit_id,active_unit,snapshot,status,message,plan_json,
            revision,done,covered,calls,tokens,max_calls,max_tokens,fallback,facts)
            VALUES(1,1,1,1,?,'paused','','{}',1,3,2000,3,300,8,800,0,5)""",
            ("a" * 64,),
        )
        db.commit()
    for action, target in [
        ("upgrade", "head"),
        ("downgrade", "0025_improvement"),
        ("upgrade", "head"),
    ]:
        run_alembic(path, action, target)
        with closing(sqlite3.connect(path)) as db:
            present = {
                r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            assert tables & present == (tables if target == "head" else set())
            assert db.execute("SELECT status,done FROM reading_runs").fetchall() == [("paused", 3)]
            assert db.execute("SELECT enabled,revision FROM improvement_consents").fetchall() == [
                (1, "b" * 32)
            ]
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_sqlite_case_numbers_do_not_rebind_workspaces(tmp_path: Path) -> None:
    path = tmp_path / "reserve.db"
    run_alembic(path, "upgrade", "0029_firm")
    insert = "INSERT INTO cases(title,claimant,employer) VALUES ('case','a','b')"
    with sqlite3.connect(path) as db:
        db.execute(insert)
        db.execute("INSERT INTO firm_rooms(id,label,case_id) VALUES ('room','shared',6)")
        db.execute(
            "INSERT INTO studio_vaults VALUES ('old',1,?)", ('{"spaces":{"a":{"case_id":8}}}',)
        )
    run_alembic(path, "upgrade", "head")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT title FROM cases WHERE id=1").fetchone() == ("case",)
        assert db.execute(insert).lastrowid == 9
        db.execute("DELETE FROM cases WHERE id=9")
        assert db.execute(insert).lastrowid == 10
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert "ix_cases_deleted_at" in indexes(db, "cases")
    run_alembic(path, "downgrade", "0029_firm")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id FROM cases ORDER BY id").fetchall() == [(1,), (10,)]


def test_encrypted_admin_case_number_survives_upgrade(tmp_path, monkeypatch):
    import hashlib

    from cryptography.fernet import Fernet

    path = tmp_path / "admin.db"
    run_alembic(path, "upgrade", "0029_firm")
    key = Fernet.generate_key()
    admin = hashlib.sha256(b"member:admin").hexdigest()
    encrypted = (
        Fernet(key).encrypt((admin + ':5\n{"spaces":{"a":{"case_id":42}}}').encode()).decode()
    )
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO studio_vaults VALUES (?,5,?)", (admin, encrypted))
    monkeypatch.delenv("LEXFLOW_FIRM_KEY", raising=False)
    with pytest.raises(subprocess.CalledProcessError) as error:
        run_alembic(path, "upgrade", "head")
    assert "LEXFLOW_FIRM_KEY" in error.value.stderr
    monkeypatch.setenv("LEXFLOW_FIRM_KEY", key.decode())
    run_alembic(path, "upgrade", "head")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT payload FROM studio_vaults").fetchone() == (encrypted,)
        assert (
            db.execute(
                "INSERT INTO cases(title,claimant,employer) VALUES ('new','a','b')"
            ).lastrowid
            == 43
        )
