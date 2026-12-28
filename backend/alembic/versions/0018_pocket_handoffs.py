"""LexFlow 手机端的移交：一次移交的材料密文，和复核人送回的意见密文。

Revision ID: 0018_pocket_handoffs
Revises: 0017_evidence_artifacts
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0018_pocket_handoffs"
down_revision: Union[str, None] = "0017_evidence_artifacts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "pocket_handoffs",
        sa.Column("session", sa.String(length=64), nullable=False),
        sa.Column("desktop_token_hash", sa.String(length=64), nullable=False),
        sa.Column("phone_token_hash", sa.String(length=64), nullable=True),
        sa.Column("phone_key", sa.String(length=87), nullable=True),
        sa.Column("nonce", sa.String(length=16), nullable=True),
        sa.Column("ciphertext", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("session"),
    )
    op.create_index("ix_pocket_handoffs_expires_at", "pocket_handoffs", ["expires_at"], unique=False)

    op.create_table(
        "pocket_advice",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session", sa.String(length=64), nullable=False),
        sa.Column("nonce", sa.String(length=16), nullable=False),
        sa.Column("ciphertext", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(["session"], ["pocket_handoffs.session"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pocket_advice_session", "pocket_advice", ["session"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_pocket_advice_session", table_name="pocket_advice")
    op.drop_table("pocket_advice")
    op.drop_index("ix_pocket_handoffs_expires_at", table_name="pocket_handoffs")
    op.drop_table("pocket_handoffs")
