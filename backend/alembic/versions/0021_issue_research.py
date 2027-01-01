"""Version-bound reviews of official sources by case and issue."""

import sqlalchemy as sa

from alembic import op

revision = "0021_issue_research"
down_revision = "0020_reviewed_matches"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            index=True,
            nullable=False,
        ),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("source_id", sa.String(160), nullable=False),
        sa.Column("previous", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("snapshot", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.UniqueConstraint(
            "case_id", "issue_id", "source_id", "previous", name="uq_research_previous"
        ),
    )


def downgrade():
    op.drop_table("research_decisions")
