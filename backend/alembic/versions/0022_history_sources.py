"""Opt-in, artifact-scoped source bytes for retained repository history."""

import sqlalchemy as sa

from alembic import op

revision = "0022_history_sources"
down_revision = "0021_issue_research"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "repository_history_sources",
        sa.Column(
            "artifact_id",
            sa.Integer(),
            sa.ForeignKey("evidence_artifacts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("digest", sa.String(64), primary_key=True),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )


def downgrade():
    op.drop_table("repository_history_sources")
