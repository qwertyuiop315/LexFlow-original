"""Add auditable, case-scoped legal research records.

Revision ID: 0008_legal_research
Revises: 0007_redaction_metadata
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0008_legal_research"
down_revision: Union[str, None] = "0007_redaction_metadata"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "legal_research_runs",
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
        sa.Column("effective_at", sa.Date(), nullable=True),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("query_set_digest", sa.String(length=64), nullable=True),
        sa.Column("stale_reason", sa.String(length=120), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("generation_version >= 1", name="ck_legal_research_runs_generation_positive"),
        sa.CheckConstraint("published_version IS NULL OR published_version >= 1", name="ck_legal_research_runs_published_positive"),
        sa.CheckConstraint(
            "status IN ('draft','awaiting_review','running','completed','published','failed','stale','cancelled')",
            name="ck_legal_research_runs_status",
        ),
        sa.CheckConstraint(
            "phase IN ('pending','generating_query','awaiting_review','searching','validating','completed','failed','stale')",
            name="ck_legal_research_runs_phase",
        ),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_unit_id"], ["work_units.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "generation_version", name="uq_legal_research_runs_case_generation"),
        sa.UniqueConstraint("case_id", "published_version", name="uq_legal_research_runs_case_published"),
    )
    op.create_index("ix_legal_research_runs_case_status", "legal_research_runs", ["case_id", "status"], unique=False)
    op.create_index("ix_legal_research_runs_case_published_version", "legal_research_runs", ["case_id", "published_version"], unique=False)

    op.create_table(
        "legal_search_queries",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=True),
        sa.Column("issue_key", sa.String(length=80), nullable=False),
        sa.Column("issue_title_snapshot", sa.String(length=255), nullable=False),
        sa.Column("issue_version", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_query_id", sa.Integer(), nullable=True),
        sa.Column("jurisdiction", sa.String(length=40), nullable=False, server_default="CN_MAINLAND"),
        sa.Column("case_type", sa.String(length=120), nullable=False),
        sa.Column("abstract_facts_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("key_dates_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("necessary_amounts_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("legal_relationships_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("base_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("llm_suggested_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("confirmed_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("document_types_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("effective_at", sa.Date(), nullable=True),
        sa.Column("query_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("phase", sa.String(length=32), nullable=False, server_default="awaiting_review"),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("executed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("revision >= 1", name="ck_legal_search_queries_revision_positive"),
        sa.CheckConstraint("status IN ('draft','confirmed','executed','stale','failed','cancelled')", name="ck_legal_search_queries_status"),
        sa.CheckConstraint("phase IN ('pending','awaiting_review','searching','validating','completed','failed','stale')", name="ck_legal_search_queries_phase"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["case_issues.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_query_id"], ["legal_search_queries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["run_id"], ["legal_research_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "issue_key", "revision", name="uq_legal_search_queries_run_issue_revision"),
    )
    op.create_index("ix_legal_search_queries_run_status", "legal_search_queries", ["run_id", "status"], unique=False)
    op.create_index("ix_legal_search_queries_case_issue", "legal_search_queries", ["case_id", "issue_id"], unique=False)

    op.create_table(
        "legal_source_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=80), nullable=False),
        sa.Column("provider_record_id", sa.String(length=180), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=False),
        sa.Column("document_type", sa.String(length=60), nullable=False),
        sa.Column("issuing_authority", sa.String(length=255), nullable=True),
        sa.Column("jurisdiction", sa.String(length=40), nullable=False),
        sa.Column("article_number", sa.String(length=120), nullable=True),
        sa.Column("article_text", sa.Text(), nullable=True),
        sa.Column("provider_summary", sa.Text(), nullable=True),
        sa.Column("promulgation_date", sa.Date(), nullable=True),
        sa.Column("effective_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="unknown"),
        sa.Column("version_label", sa.String(length=160), nullable=True),
        sa.Column("source_url", sa.String(length=1000), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("source_identity_hash", sa.String(length=64), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("raw_response_reference", sa.String(length=500), nullable=True),
        sa.Column("validation_status", sa.String(length=32), nullable=False, server_default="UNKNOWN"),
        sa.Column("validation_messages_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("validated_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("status IN ('effective','amended','repealed','not_yet_effective','unknown')", name="ck_legal_source_records_status"),
        sa.CheckConstraint("validation_status IN ('VALID','VALID_WITH_WARNING','INVALID','UNKNOWN')", name="ck_legal_source_records_validation_status"),
        sa.CheckConstraint("length(source_identity_hash) > 0", name="ck_legal_source_records_identity_nonempty"),
        sa.CheckConstraint("length(content_hash) > 0", name="ck_legal_source_records_content_hash_nonempty"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("case_id", "source_identity_hash", "content_hash", name="uq_legal_source_records_case_identity_content"),
    )
    op.create_index("ix_legal_source_records_case_identity", "legal_source_records", ["case_id", "source_identity_hash"], unique=False)
    op.create_index("ix_legal_source_records_case_validation", "legal_source_records", ["case_id", "validation_status"], unique=False)

    op.create_table(
        "issue_legal_citations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("query_id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=True),
        sa.Column("source_record_id", sa.Integer(), nullable=False),
        sa.Column("selection_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("decision_reason", sa.String(length=500), nullable=True),
        sa.Column("warning_acknowledged_at", sa.DateTime(), nullable=True),
        sa.Column("citation_label", sa.String(length=255), nullable=True),
        sa.Column("selected_excerpt", sa.Text(), nullable=True),
        sa.Column("source_content_hash_snapshot", sa.String(length=64), nullable=False),
        sa.Column("validation_status_snapshot", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("selection_status IN ('pending','adopted','rejected')", name="ck_issue_legal_citations_selection_status"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["case_issues.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["query_id"], ["legal_search_queries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_record_id"], ["legal_source_records.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("query_id", "source_record_id", name="uq_issue_legal_citations_query_source"),
    )
    op.create_index("ix_issue_legal_citations_case_issue", "issue_legal_citations", ["case_id", "issue_id"], unique=False)
    op.create_index("ix_issue_legal_citations_query_selection", "issue_legal_citations", ["query_id", "selection_status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_issue_legal_citations_query_selection", table_name="issue_legal_citations")
    op.drop_index("ix_issue_legal_citations_case_issue", table_name="issue_legal_citations")
    op.drop_table("issue_legal_citations")
    op.drop_index("ix_legal_source_records_case_validation", table_name="legal_source_records")
    op.drop_index("ix_legal_source_records_case_identity", table_name="legal_source_records")
    op.drop_table("legal_source_records")
    op.drop_index("ix_legal_search_queries_case_issue", table_name="legal_search_queries")
    op.drop_index("ix_legal_search_queries_run_status", table_name="legal_search_queries")
    op.drop_table("legal_search_queries")
    op.drop_index("ix_legal_research_runs_case_published_version", table_name="legal_research_runs")
    op.drop_index("ix_legal_research_runs_case_status", table_name="legal_research_runs")
    op.drop_table("legal_research_runs")
