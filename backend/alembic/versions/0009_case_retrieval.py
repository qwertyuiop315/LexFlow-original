"""Add the case retrieval domain read model.

Revision ID: 0009_case_retrieval
Revises: 0008_legal_research
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0009_case_retrieval"
down_revision: Union[str, None] = "0008_legal_research"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "case_retrieval_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("work_unit_id", sa.Integer(), nullable=True),
        sa.Column("generation_version", sa.Integer(), nullable=False),
        sa.Column("published_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("phase", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("material_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fact_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("issue_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("redaction_digest", sa.String(length=64), nullable=True),
        sa.Column("redaction_references_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("legal_research_run_id", sa.Integer(), nullable=True),
        sa.Column("legal_research_published_version", sa.Integer(), nullable=True),
        sa.Column("legal_research_digest", sa.String(length=64), nullable=True),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("query_set_digest", sa.String(length=64), nullable=True),
        sa.Column("retrieval_digest", sa.String(length=64), nullable=True),
        sa.Column("stale_reason", sa.String(length=120), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("generation_version >= 1", name="ck_case_retrieval_runs_generation_positive"),
        sa.CheckConstraint("published_version IS NULL OR published_version >= 1", name="ck_case_retrieval_runs_published_positive"),
        sa.CheckConstraint(
            "status IN ('draft','awaiting_review','running','completed','published','failed','stale','cancelled')",
            name="ck_case_retrieval_runs_status",
        ),
        sa.CheckConstraint(
            "phase IN ('pending','generating_query','awaiting_review','searching','validating','completed','failed','stale')",
            name="ck_case_retrieval_runs_phase",
        ),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_unit_id"], ["work_units.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["legal_research_run_id"], ["legal_research_runs.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "generation_version", name="uq_case_retrieval_runs_case_generation"),
        sa.UniqueConstraint("case_id", "published_version", name="uq_case_retrieval_runs_case_published"),
    )
    op.create_index("ix_case_retrieval_runs_case_status", "case_retrieval_runs", ["case_id", "status"], unique=False)
    op.create_index("ix_case_retrieval_runs_case_published_version", "case_retrieval_runs", ["case_id", "published_version"], unique=False)

    op.create_table(
        "case_search_queries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_query_id", sa.Integer(), nullable=True),
        sa.Column("jurisdiction", sa.String(length=80), nullable=True),
        sa.Column("case_type", sa.String(length=120), nullable=True),
        sa.Column("cause_of_action", sa.String(length=255), nullable=True),
        sa.Column("abstract_facts_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("legal_relationships_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("procedural_posture", sa.String(length=255), nullable=True),
        sa.Column("court_levels_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("date_range_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("legal_anchor_citation_ids_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("base_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("ai_suggested_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("confirmed_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("query_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("result_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("result_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("no_results_confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("revision >= 1", name="ck_case_search_queries_revision_positive"),
        sa.CheckConstraint("result_count >= 0", name="ck_case_search_queries_result_count_nonnegative"),
        sa.CheckConstraint("status IN ('draft','confirmed','executed','stale','failed','cancelled')", name="ck_case_search_queries_status"),
        sa.CheckConstraint("result_status IN ('pending','results_available','no_results','failed')", name="ck_case_search_queries_result_status"),
        sa.ForeignKeyConstraint(["run_id"], ["case_retrieval_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["case_issues.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_query_id"], ["case_search_queries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "issue_id", "revision", name="uq_case_search_queries_run_issue_revision"),
    )
    op.create_index("ix_case_search_queries_run_status", "case_search_queries", ["run_id", "status"], unique=False)
    op.create_index("ix_case_search_queries_case_issue", "case_search_queries", ["case_id", "issue_id"], unique=False)

    op.create_table(
        "judicial_case_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=80), nullable=False),
        sa.Column("provider_record_id", sa.String(length=180), nullable=False),
        sa.Column("case_name", sa.String(length=500), nullable=True),
        sa.Column("case_number", sa.String(length=180), nullable=True),
        sa.Column("court_name", sa.String(length=255), nullable=True),
        sa.Column("court_level", sa.String(length=80), nullable=True),
        sa.Column("jurisdiction", sa.String(length=80), nullable=True),
        sa.Column("document_type", sa.String(length=80), nullable=True),
        sa.Column("cause_of_action", sa.String(length=255), nullable=True),
        sa.Column("procedure", sa.String(length=120), nullable=True),
        sa.Column("judgment_date", sa.Date(), nullable=True),
        sa.Column("outcome", sa.String(length=255), nullable=True),
        sa.Column("provider_summary", sa.Text(), nullable=True),
        sa.Column("source_excerpt", sa.Text(), nullable=True),
        sa.Column("content_kind", sa.String(length=32), nullable=False, server_default="UNKNOWN"),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("validation_status", sa.String(length=32), nullable=False, server_default="UNKNOWN"),
        sa.Column("validation_messages_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("source_identity_hash", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("retrieved_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("content_kind IN ('FULL_TEXT','EXCERPT','SUMMARY_ONLY','UNKNOWN')", name="ck_judicial_case_records_content_kind"),
        sa.CheckConstraint("validation_status IN ('VALID','VALID_WITH_WARNING','INVALID','UNKNOWN')", name="ck_judicial_case_records_validation_status"),
        sa.CheckConstraint("length(source_identity_hash) > 0", name="ck_judicial_case_records_identity_nonempty"),
        sa.CheckConstraint("length(content_hash) > 0", name="ck_judicial_case_records_content_hash_nonempty"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "source_identity_hash", "content_hash", name="uq_judicial_case_records_case_identity_content"),
    )
    op.create_index("ix_judicial_case_records_case_provider", "judicial_case_records", ["case_id", "provider"], unique=False)
    op.create_index("ix_judicial_case_records_case_validation", "judicial_case_records", ["case_id", "validation_status"], unique=False)

    op.create_table(
        "issue_case_citations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("query_id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("source_record_id", sa.Integer(), nullable=False),
        sa.Column("provider_rank", sa.Integer(), nullable=True),
        sa.Column("ranking_model_version", sa.String(length=120), nullable=True),
        sa.Column("ranking_features_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("ranking_digest", sa.String(length=64), nullable=True),
        sa.Column("selection_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("legal_treatment", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("decision_reason", sa.String(length=500), nullable=True),
        sa.Column("selected_excerpt", sa.Text(), nullable=True),
        sa.Column("similarity_notes", sa.Text(), nullable=True),
        sa.Column("difference_notes", sa.Text(), nullable=True),
        sa.Column("applicability_limits", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("selection_status IN ('pending','adopted','rejected')", name="ck_issue_case_citations_selection_status"),
        sa.CheckConstraint("legal_treatment IN ('supporting','adverse','distinguished','neutral','mixed','unknown')", name="ck_issue_case_citations_legal_treatment"),
        sa.CheckConstraint("provider_rank IS NULL OR provider_rank >= 1", name="ck_issue_case_citations_provider_rank_positive"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["query_id"], ["case_search_queries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["case_issues.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_record_id"], ["judicial_case_records.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("query_id", "source_record_id", name="uq_issue_case_citations_query_source"),
    )
    op.create_index("ix_issue_case_citations_case_issue", "issue_case_citations", ["case_id", "issue_id"], unique=False)
    op.create_index("ix_issue_case_citations_query_selection", "issue_case_citations", ["query_id", "selection_status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_issue_case_citations_query_selection", table_name="issue_case_citations")
    op.drop_index("ix_issue_case_citations_case_issue", table_name="issue_case_citations")
    op.drop_table("issue_case_citations")
    op.drop_index("ix_judicial_case_records_case_validation", table_name="judicial_case_records")
    op.drop_index("ix_judicial_case_records_case_provider", table_name="judicial_case_records")
    op.drop_table("judicial_case_records")
    op.drop_index("ix_case_search_queries_case_issue", table_name="case_search_queries")
    op.drop_index("ix_case_search_queries_run_status", table_name="case_search_queries")
    op.drop_table("case_search_queries")
    op.drop_index("ix_case_retrieval_runs_case_published_version", table_name="case_retrieval_runs")
    op.drop_index("ix_case_retrieval_runs_case_status", table_name="case_retrieval_runs")
    op.drop_table("case_retrieval_runs")
