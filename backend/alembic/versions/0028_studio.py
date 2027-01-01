"""Private counsel workspaces."""

import sqlalchemy as sa

from alembic import op

revision = "0028_studio"
down_revision = "0027_issue_sets"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "studio_vaults",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
    )


def downgrade():
    op.drop_table("studio_vaults")
