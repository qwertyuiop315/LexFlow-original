"""Add the Prompt 09 unified evidence artifact model.

Revision ID: 0017_evidence_artifacts
Revises: 0016_skill_execution_policy_audit
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0017_evidence_artifacts"
down_revision: Union[str, None] = "0016_skill_execution_policy_audit"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "evidence_artifacts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=True),
        sa.Column("artifact_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False, server_default=""),
        sa.Column("source_type", sa.String(length=40), nullable=False, server_default="upload"),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("mime_type", sa.String(length=150), nullable=True),
        sa.Column("size", sa.BigInteger(), nullable=True),
        sa.Column("duration", sa.Float(), nullable=True),
        sa.Column("dimensions", sa.String(length=40), nullable=True),
        sa.Column("source_sha256", sa.String(length=64), nullable=True),
        sa.Column("derived_sha256", sa.String(length=64), nullable=True),
        sa.Column("storage_policy", sa.String(length=40), nullable=False, server_default="browser_only"),
        sa.Column("confidentiality_level", sa.String(length=40), nullable=False, server_default="standard"),
        sa.Column("status", sa.String(length=40), nullable=False, server_default="pending_review"),
        sa.Column("model_hash", sa.String(length=64), nullable=True),
        sa.Column("engine", sa.String(length=120), nullable=True),
        sa.Column("payload", sa.Text(), nullable=True),
        sa.Column("created_by", sa.String(length=120), nullable=False, server_default="system"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("deleted_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint(
            "artifact_type IN ('document','media','detection','comparison','keyframe','ocr','report')",
            name="ck_evidence_artifacts_artifact_type",
        ),
        sa.CheckConstraint(
            "source_type IN ('upload','benchmark','external','case_material')",
            name="ck_evidence_artifacts_source_type",
        ),
        sa.CheckConstraint(
            "storage_policy IN ('browser_only','local_case_store','external_reference')",
            name="ck_evidence_artifacts_storage_policy",
        ),
        sa.CheckConstraint(
            "status IN ('draft','pending_review','confirmed','superseded','invalid')",
            name="ck_evidence_artifacts_status",
        ),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_artifacts_case_id", "evidence_artifacts", ["case_id"], unique=False)
    op.create_index("ix_evidence_artifacts_source_sha256", "evidence_artifacts", ["source_sha256"], unique=False)
    op.create_index("ix_evidence_artifacts_deleted_at", "evidence_artifacts", ["deleted_at"], unique=False)
    op.create_index("ix_evidence_artifacts_case_status", "evidence_artifacts", ["case_id", "status"], unique=False)

    op.create_table(
        "evidence_derivations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("parent_artifact_id", sa.Integer(), nullable=False),
        sa.Column("child_artifact_id", sa.Integer(), nullable=False),
        sa.Column("operation", sa.String(length=80), nullable=False),
        sa.Column("tool_name", sa.String(length=120), nullable=True),
        sa.Column("tool_version", sa.String(length=40), nullable=True),
        sa.Column("model_hash", sa.String(length=64), nullable=True),
        sa.Column("parameters", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["parent_artifact_id"], ["evidence_artifacts.id"]),
        sa.ForeignKeyConstraint(["child_artifact_id"], ["evidence_artifacts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_derivations_parent_artifact_id", "evidence_derivations", ["parent_artifact_id"], unique=False)
    op.create_index("ix_evidence_derivations_child_artifact_id", "evidence_derivations", ["child_artifact_id"], unique=False)

    op.create_table(
        "evidence_reviews",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("artifact_id", sa.Integer(), nullable=False),
        sa.Column("reviewer", sa.String(length=120), nullable=False, server_default="system"),
        sa.Column("decision", sa.String(length=40), nullable=False),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewed_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint(
            "decision IN ('confirmed','rejected','needs_more')",
            name="ck_evidence_reviews_decision",
        ),
        sa.ForeignKeyConstraint(["artifact_id"], ["evidence_artifacts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_reviews_artifact_id", "evidence_reviews", ["artifact_id"], unique=False)

    op.create_table(
        "evidence_links",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("artifact_id", sa.Integer(), nullable=False),
        sa.Column("target_type", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.String(length=120), nullable=False),
        sa.Column("relation", sa.String(length=80), nullable=False, server_default="supports"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint(
            "target_type IN ('fact','issue','legal_source','case_citation','document_section')",
            name="ck_evidence_links_target_type",
        ),
        sa.ForeignKeyConstraint(["artifact_id"], ["evidence_artifacts.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_evidence_links_artifact_id", "evidence_links", ["artifact_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_evidence_links_artifact_id", table_name="evidence_links")
    op.drop_table("evidence_links")
    op.drop_index("ix_evidence_reviews_artifact_id", table_name="evidence_reviews")
    op.drop_table("evidence_reviews")
    op.drop_index("ix_evidence_derivations_child_artifact_id", table_name="evidence_derivations")
    op.drop_index("ix_evidence_derivations_parent_artifact_id", table_name="evidence_derivations")
    op.drop_table("evidence_derivations")
    op.drop_index("ix_evidence_artifacts_case_status", table_name="evidence_artifacts")
    op.drop_index("ix_evidence_artifacts_deleted_at", table_name="evidence_artifacts")
    op.drop_index("ix_evidence_artifacts_source_sha256", table_name="evidence_artifacts")
    op.drop_index("ix_evidence_artifacts_case_id", table_name="evidence_artifacts")
    op.drop_table("evidence_artifacts")
