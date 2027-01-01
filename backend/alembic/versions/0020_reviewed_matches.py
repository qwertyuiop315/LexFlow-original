"""Optional case-owned originals, evidence decisions and lawyer draft snapshots."""

import sqlalchemy as sa

from alembic import op

revision = "0020_reviewed_matches"
down_revision = "0019_pocket_files"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "counsel_drafts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("source_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("snapshot", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
    )
    op.create_table(
        "repository_match_sources",
        sa.Column(
            "artifact_id",
            sa.Integer(),
            sa.ForeignKey("evidence_artifacts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("side", sa.String(1), primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "issue_evidence_positions",
        sa.Column(
            "issue_id",
            sa.Integer(),
            sa.ForeignKey("case_issues.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "evidence_id",
            sa.Integer(),
            sa.ForeignKey("evidences.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("basis", sa.String(64), nullable=False),
        sa.Column("direction", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("counsel_drafts")
    op.drop_table("issue_evidence_positions")
    op.drop_table("repository_match_sources")
