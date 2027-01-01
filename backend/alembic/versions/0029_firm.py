"""Firm identities, rooms, access grants and audit trail."""

import sqlalchemy as sa

from alembic import op

revision = "0029_firm"
down_revision = "0028_studio"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "firm_members",
        sa.Column("name", sa.String(48), primary_key=True),
        sa.Column("admin", sa.Boolean, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.Column("password", sa.Text, nullable=False),
        sa.Column("invite", sa.String(64), nullable=False),
        sa.Column("expires", sa.DateTime),
        sa.Column("failures", sa.Integer, nullable=False),
        sa.Column("blocked", sa.DateTime),
        sa.Column("generation", sa.Integer, nullable=False),
    )
    op.create_table(
        "firm_sessions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("member", sa.String(48), sa.ForeignKey("firm_members.name"), nullable=False),
        sa.Column("generation", sa.Integer, nullable=False),
        sa.Column("expires", sa.DateTime, nullable=False),
    )
    op.create_table(
        "firm_rooms",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("case_id", sa.Integer),
    )
    op.create_table(
        "firm_grants",
        sa.Column("room", sa.String(32), sa.ForeignKey("firm_rooms.id"), primary_key=True),
        sa.Column("member", sa.String(48), sa.ForeignKey("firm_members.name"), primary_key=True),
        sa.Column("role", sa.String(12), nullable=False),
    )
    op.create_table(
        "firm_audit",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("at", sa.DateTime, nullable=False),
        sa.Column("actor", sa.String(48), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("target", sa.String(96), nullable=False),
    )


def downgrade():
    op.drop_table("firm_audit")
    op.drop_table("firm_grants")
    op.drop_table("firm_rooms")
    op.drop_table("firm_sessions")
    op.drop_table("firm_members")
