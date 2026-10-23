"""add complete Skill execution audit metadata

Revision ID: 0016_skill_execution_policy_audit
Revises: 0015_legal_research_intelligence
"""

from alembic import op
import sqlalchemy as sa


revision = "0016_skill_execution_policy_audit"
down_revision = "0015_legal_research_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Alembic creates version_num as VARCHAR(32), while this revision id is 33
    # characters. Widen it before Alembic records the completed migration.
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column(
            "alembic_version",
            "version_num",
            existing_type=sa.String(length=32),
            type_=sa.String(length=64),
            existing_nullable=False,
        )
    op.add_column("ai_execution_logs", sa.Column("skill_version", sa.String(length=40), nullable=True))
    op.add_column("ai_execution_logs", sa.Column("input_digest", sa.String(length=64), nullable=True))
    op.add_column("ai_execution_logs", sa.Column("output_digest", sa.String(length=64), nullable=True))
    op.add_column(
        "ai_execution_logs",
        sa.Column("review_status", sa.String(length=40), nullable=False, server_default="pending_review"),
    )
    op.create_index("ix_ai_execution_logs_skill_version", "ai_execution_logs", ["skill_name", "skill_version"])


def downgrade() -> None:
    op.drop_index("ix_ai_execution_logs_skill_version", table_name="ai_execution_logs")
    op.drop_column("ai_execution_logs", "review_status")
    op.drop_column("ai_execution_logs", "output_digest")
    op.drop_column("ai_execution_logs", "input_digest")
    op.drop_column("ai_execution_logs", "skill_version")
