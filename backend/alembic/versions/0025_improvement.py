"""Local case-specific consent and explicit categorical feedback only."""

import sqlalchemy as sa

from alembic import op

revision = "0025_improvement"
down_revision = "0024_read_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "improvement_consents",
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.String(32), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "fact_feedback",
        sa.Column(
            "case_id",
            sa.Integer(),
            sa.ForeignKey("improvement_consents.case_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "fact_id",
            sa.Integer(),
            sa.ForeignKey("case_facts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("material_version", sa.Integer(), nullable=False),
        sa.Column("fact_version", sa.Integer(), nullable=False),
        sa.Column("fact_updated_at", sa.DateTime(), nullable=False),
        sa.Column("reason", sa.String(32), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
    )


def downgrade():
    op.drop_table("fact_feedback")
    op.drop_table("improvement_consents")
