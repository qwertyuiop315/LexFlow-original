"""Add MVP2 redaction policy, lineage, and entity metadata.

Revision ID: 0007_redaction_metadata
Revises: 0006_report_version_lineage
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_redaction_metadata"
down_revision: Union[str, None] = "0006_report_version_lineage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("redaction_records") as batch_op:
        batch_op.add_column(sa.Column("detection_mode", sa.String(length=40), nullable=False, server_default="REGEX_ONLY"))
        batch_op.add_column(sa.Column("policy", sa.String(length=40), nullable=False, server_default="BALANCED"))
        batch_op.add_column(sa.Column("error_code", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("error_message", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("source_material_version", sa.Integer(), nullable=False, server_default="0"))
        batch_op.create_index("ix_redaction_records_case_status", ["case_id", "status"], unique=False)
        batch_op.create_index(
            "ix_redaction_records_case_source_material_version",
            ["case_id", "source_material_version"],
            unique=False,
        )

    with op.batch_alter_table("redaction_items") as batch_op:
        batch_op.add_column(sa.Column("canonical_entity_id", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("risk_level", sa.String(length=20), nullable=False, server_default="MEDIUM"))
        batch_op.add_column(sa.Column("detection_method", sa.String(length=20), nullable=False, server_default="USER"))
        batch_op.add_column(sa.Column("requires_confirmation", sa.Boolean(), nullable=False, server_default=sa.true()))
        batch_op.create_check_constraint("ck_redaction_items_start_offset_nonnegative", "start_offset >= 0")
        batch_op.create_check_constraint("ck_redaction_items_valid_offsets", "end_offset > start_offset")
        batch_op.create_index("ix_redaction_items_canonical_entity_id", ["canonical_entity_id"], unique=False)
        batch_op.create_index("ix_redaction_items_redaction_risk", ["redaction_id", "risk_level"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("redaction_items") as batch_op:
        batch_op.drop_index("ix_redaction_items_redaction_risk")
        batch_op.drop_index("ix_redaction_items_canonical_entity_id")
        batch_op.drop_constraint("ck_redaction_items_valid_offsets", type_="check")
        batch_op.drop_constraint("ck_redaction_items_start_offset_nonnegative", type_="check")
        batch_op.drop_column("requires_confirmation")
        batch_op.drop_column("detection_method")
        batch_op.drop_column("risk_level")
        batch_op.drop_column("canonical_entity_id")

    with op.batch_alter_table("redaction_records") as batch_op:
        batch_op.drop_index("ix_redaction_records_case_source_material_version")
        batch_op.drop_index("ix_redaction_records_case_status")
        batch_op.drop_column("source_material_version")
        batch_op.drop_column("error_message")
        batch_op.drop_column("error_code")
        batch_op.drop_column("policy")
        batch_op.drop_column("detection_mode")
