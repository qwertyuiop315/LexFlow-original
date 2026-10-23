"""add skill name and execution mode to ai execution audit

Revision ID: 0014_skill_audit
Revises: 0013_llm_gateway
"""

from alembic import op
import sqlalchemy as sa

revision = "0014_skill_audit"
down_revision = "0013_llm_gateway"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_execution_logs", sa.Column("skill_name", sa.String(length=120), nullable=True))
    op.add_column("ai_execution_logs", sa.Column("execution_mode", sa.String(length=40), nullable=False, server_default="llm"))


def downgrade() -> None:
    op.drop_column("ai_execution_logs", "execution_mode")
    op.drop_column("ai_execution_logs", "skill_name")
