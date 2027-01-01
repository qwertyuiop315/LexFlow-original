"""Case-scoped reading memory, citation positions, review decisions and questions."""

import sqlalchemy as sa

from alembic import op

revision = "0026_dossier"
down_revision = "0025_improvement"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "case_dossiers",
        sa.Column(
            "case_id", sa.Integer(), sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("revision", sa.String(32), nullable=False),
        sa.Column("snapshot", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
    )


def downgrade():
    op.drop_table("case_dossiers")
