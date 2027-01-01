"""Case-local drafts awaiting review, generated documents and manual register entries."""

import sqlalchemy as sa

from alembic import op

revision = "0023_counsel_records"
down_revision = "0022_history_sources"
branch_labels = None
depends_on = None


def _record_columns():
    return (
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("snapshot", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
    )


def upgrade():
    op.create_table(
        "counsel_holds",
        *_record_columns(),
        sa.Column("title", sa.String(80), nullable=False),
    )
    op.create_table(
        "counsel_releases",
        *_record_columns(),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("docx_sha256", sa.String(64), nullable=False, index=True),
    )
    op.create_table(
        "counsel_release_events",
        *_record_columns(),
        sa.Column(
            "release_id",
            sa.Integer(),
            sa.ForeignKey("counsel_releases.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("previous_id", sa.Integer(), nullable=False),
        sa.UniqueConstraint("release_id", "previous_id", name="uq_counsel_event_predecessor"),
    )


def downgrade():
    op.drop_table("counsel_release_events")
    op.drop_table("counsel_releases")
    op.drop_table("counsel_holds")
