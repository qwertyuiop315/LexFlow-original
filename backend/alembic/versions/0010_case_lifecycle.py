"""Add recoverable case lifecycle metadata.

Revision ID: 0010_case_lifecycle
Revises: 0009_case_retrieval
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0010_case_lifecycle"
down_revision: Union[str, None] = "0009_case_retrieval"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cases", sa.Column("deleted_at", sa.DateTime(), nullable=True))
    op.add_column("cases", sa.Column("deleted_from_status", sa.String(length=50), nullable=True))
    op.create_index("ix_cases_deleted_at", "cases", ["deleted_at"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_cases_deleted_at", table_name="cases")
    op.drop_column("cases", "deleted_from_status")
    op.drop_column("cases", "deleted_at")
