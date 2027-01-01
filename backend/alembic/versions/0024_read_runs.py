"""Durable, case-scoped reading jobs and segment checkpoints."""

import sqlalchemy as sa

from alembic import op

revision = "0024_read_runs"
down_revision = "0023_counsel_records"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "reading_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("cases.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("unit_id", sa.Integer(), nullable=False, index=True),
        sa.Column("active_unit", sa.Integer(), unique=True),
        sa.Column("snapshot", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("plan_json", sa.Text(), nullable=False),
        sa.Column("lease_until", sa.DateTime()),
        *(
            sa.Column(name, sa.Integer(), nullable=False)
            for name in (
                "revision",
                "done",
                "covered",
                "calls",
                "tokens",
                "max_calls",
                "max_tokens",
                "fallback",
                "facts",
            )
        ),
    )
    op.create_table(
        "reading_parts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Integer(),
            sa.ForeignKey("reading_runs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("begin_at", sa.Integer(), nullable=False),
        sa.Column("end_at", sa.Integer(), nullable=False),
        sa.Column("result", sa.Text()),
        sa.UniqueConstraint("run_id", "ordinal", "begin_at", name="uq_reading_interval"),
    )


def downgrade():
    op.drop_table("reading_parts")
    op.drop_table("reading_runs")
