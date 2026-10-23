"""Add structured legal issue quality fields and case issue inputs.

Revision ID: 0011_issue_quality
Revises: 0010_case_lifecycle
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0011_issue_quality"
down_revision: Union[str, None] = "0010_case_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("cases", sa.Column("claims", sa.Text(), nullable=False, server_default=""))
    op.add_column("cases", sa.Column("defenses", sa.Text(), nullable=False, server_default=""))
    op.add_column("cases", sa.Column("procedural_posture", sa.String(length=255), nullable=False, server_default=""))
    op.add_column("case_issues", sa.Column("issue_type", sa.String(length=80), nullable=False, server_default="一般法律争点"))
    op.add_column("case_issues", sa.Column("elements_json", sa.Text(), nullable=False, server_default="[]"))
    op.add_column("case_issues", sa.Column("burden_of_proof_json", sa.Text(), nullable=False, server_default="[]"))


def downgrade() -> None:
    op.drop_column("case_issues", "burden_of_proof_json")
    op.drop_column("case_issues", "elements_json")
    op.drop_column("case_issues", "issue_type")
    op.drop_column("cases", "procedural_posture")
    op.drop_column("cases", "defenses")
    op.drop_column("cases", "claims")
