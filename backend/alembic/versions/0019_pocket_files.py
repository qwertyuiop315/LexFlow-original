"""LexFlow 手机端一起交来的原文件：只有密文，切成小段存。

Revision ID: 0019_pocket_files
Revises: 0018_pocket_handoffs
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0019_pocket_files"
down_revision: Union[str, None] = "0018_pocket_handoffs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pocket_files",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session", sa.String(length=64), nullable=False),
        sa.Column("material", sa.String(length=64), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(["session"], ["pocket_handoffs.session"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pocket_files_session_material", "pocket_files", ["session", "material"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_pocket_files_session_material", table_name="pocket_files")
    op.drop_table("pocket_files")
