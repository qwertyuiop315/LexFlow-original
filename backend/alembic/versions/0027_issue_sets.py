"""Immutable reference sets for individual reviewed issues."""

import sqlalchemy as sa

from alembic import op

revision = "0027_issue_sets"
down_revision = "0026_dossier"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "counsel_issue_sets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("previous", sa.Integer(), nullable=False),
        sa.Column("snapshot", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("case_id", "issue_id", "previous", name="uq_counsel_set_parent"),
    )


def downgrade():
    op.drop_table("counsel_issue_sets")
