"""unified llm settings and execution audit

Revision ID: 0013_llm_gateway
Revises: 0012_legal_reasoning_engine
"""

from alembic import op
import sqlalchemy as sa

revision = "0013_llm_gateway"
down_revision = "0012_legal_reasoning_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_settings",
        sa.Column("key", sa.String(length=120), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_table(
        "ai_execution_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_type", sa.String(length=100), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("success", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("prompt_version", sa.String(length=100), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_ai_execution_logs_created_at", "ai_execution_logs", ["created_at"])
    op.create_index("ix_ai_execution_logs_task_provider", "ai_execution_logs", ["task_type", "provider"])


def downgrade() -> None:
    op.drop_index("ix_ai_execution_logs_task_provider", table_name="ai_execution_logs")
    op.drop_index("ix_ai_execution_logs_created_at", table_name="ai_execution_logs")
    op.drop_table("ai_execution_logs")
    op.drop_table("system_settings")
