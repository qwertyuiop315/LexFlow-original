"""Add legal reasoning engine domain tables.

Revision ID: 0012_legal_reasoning_engine
Revises: 0011_issue_quality
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0012_legal_reasoning_engine"
down_revision: Union[str, None] = "0011_issue_quality"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "legal_reasoning_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("work_unit_id", sa.Integer(), nullable=True),
        sa.Column("ai_output_id", sa.Integer(), nullable=True),
        sa.Column("engine_code", sa.String(length=80), nullable=False),
        sa.Column("framework_code", sa.String(length=120), nullable=False),
        sa.Column("classification_code", sa.String(length=120), nullable=False),
        sa.Column("classification_confidence", sa.Float(), nullable=True),
        sa.Column("classification_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("generation_version", sa.Integer(), nullable=False),
        sa.Column("adopted_version", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="draft"),
        sa.Column("phase", sa.String(length=32), nullable=False, server_default="classifying"),
        sa.Column("material_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fact_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("source_issue_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("material_digest", sa.String(length=64), nullable=True),
        sa.Column("redaction_digest", sa.String(length=64), nullable=True),
        sa.Column("redaction_references_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("intake_digest", sa.String(length=64), nullable=False),
        sa.Column("input_hash", sa.String(length=64), nullable=False),
        sa.Column("output_digest", sa.String(length=64), nullable=True),
        sa.Column("projection_digest", sa.String(length=64), nullable=True),
        sa.Column("methodology_version", sa.String(length=80), nullable=False),
        sa.Column("prompt_version", sa.String(length=80), nullable=True),
        sa.Column("engine_version", sa.String(length=80), nullable=False),
        sa.Column("stale_reason", sa.String(length=255), nullable=True),
        sa.Column("error_code", sa.String(length=100), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("adopted_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["work_unit_id"], ["work_units.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["ai_output_id"], ["ai_outputs.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("case_id", "generation_version", name="uq_legal_reasoning_snapshots_case_generation"),
        sa.UniqueConstraint("case_id", "adopted_version", name="uq_legal_reasoning_snapshots_case_adopted"),
        sa.UniqueConstraint("ai_output_id", name="uq_legal_reasoning_snapshots_ai_output"),
        sa.CheckConstraint("generation_version >= 1", name="ck_legal_reasoning_snapshots_generation_positive"),
        sa.CheckConstraint("adopted_version IS NULL OR adopted_version >= 1", name="ck_legal_reasoning_snapshots_adopted_positive"),
        sa.CheckConstraint(
            "classification_confidence IS NULL OR (classification_confidence >= 0 AND classification_confidence <= 1)",
            name="ck_legal_reasoning_snapshots_confidence_range",
        ),
        sa.CheckConstraint(
            "status IN ('draft','awaiting_review','adopted','stale','superseded','failed','cancelled')",
            name="ck_legal_reasoning_snapshots_status",
        ),
        sa.CheckConstraint(
            "phase IN ('classifying','claims','elements','issues','awaiting_review','adopted','failed','stale')",
            name="ck_legal_reasoning_snapshots_phase",
        ),
    )
    op.create_index("ix_legal_reasoning_snapshots_case_status", "legal_reasoning_snapshots", ["case_id", "status"])
    op.create_index("ix_legal_reasoning_snapshots_case_adopted", "legal_reasoning_snapshots", ["case_id", "adopted_version"])
    op.create_index("ix_legal_reasoning_snapshots_case_input_hash", "legal_reasoning_snapshots", ["case_id", "input_hash"])
    op.create_index("ix_legal_reasoning_snapshots_work_unit", "legal_reasoning_snapshots", ["work_unit_id"])

    op.create_table(
        "reasoning_claims",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("claim_key", sa.String(length=120), nullable=False),
        sa.Column("claimant_role", sa.String(length=120), nullable=True),
        sa.Column("respondent_role", sa.String(length=120), nullable=True),
        sa.Column("claim_type", sa.String(length=80), nullable=False),
        sa.Column("relief_type", sa.String(length=80), nullable=True),
        sa.Column("requested_relief", sa.Text(), nullable=True),
        sa.Column("amount_text", sa.String(length=120), nullable=True),
        sa.Column("currency", sa.String(length=12), nullable=True),
        sa.Column("contract_relationship", sa.String(length=255), nullable=True),
        sa.Column("legal_basis_hypothesis", sa.Text(), nullable=True),
        sa.Column("source_intake_field", sa.String(length=80), nullable=True),
        sa.Column("priority", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("review_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("human_revision", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["snapshot_id"], ["legal_reasoning_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("snapshot_id", "claim_key", name="uq_reasoning_claims_snapshot_key"),
        sa.CheckConstraint(
            "claim_type IN ('PAYMENT_OBLIGATION','SPECIFIC_PERFORMANCE','BREACH_DAMAGES','LIQUIDATED_DAMAGES','TERMINATION_FOR_BREACH','RESTITUTION_AFTER_TERMINATION')",
            name="ck_reasoning_claims_claim_type",
        ),
        sa.CheckConstraint("priority IN ('high','medium','low')", name="ck_reasoning_claims_priority"),
        sa.CheckConstraint(
            "review_status IN ('pending','adopted','rejected','modified')",
            name="ck_reasoning_claims_review_status",
        ),
    )
    op.create_index("ix_reasoning_claims_case_snapshot", "reasoning_claims", ["case_id", "snapshot_id"])
    op.create_index("ix_reasoning_claims_snapshot_review", "reasoning_claims", ["snapshot_id", "review_status"])
    op.create_index("ix_reasoning_claims_case_type", "reasoning_claims", ["case_id", "claim_type"])

    op.create_table(
        "reasoning_elements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("claim_id", sa.Integer(), nullable=False),
        sa.Column("element_key", sa.String(length=120), nullable=False),
        sa.Column("element_type", sa.String(length=32), nullable=False),
        sa.Column("template_version", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("legal_question", sa.Text(), nullable=False),
        sa.Column("burden_party", sa.String(length=120), nullable=True),
        sa.Column("fact_status", sa.String(length=20), nullable=False, server_default="unknown"),
        sa.Column("assessment", sa.String(length=24), nullable=False, server_default="uncertain"),
        sa.Column("reasoning", sa.Text(), nullable=True),
        sa.Column("evidence_need", sa.Text(), nullable=True),
        sa.Column("research_question", sa.Text(), nullable=True),
        sa.Column("review_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("human_revision", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["snapshot_id"], ["legal_reasoning_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["reasoning_claims.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("claim_id", "element_key", name="uq_reasoning_elements_claim_key"),
        sa.CheckConstraint(
            "element_type IN ('right_creation','right_obstruction','right_extinction','defense','remedy','procedure')",
            name="ck_reasoning_elements_type",
        ),
        sa.CheckConstraint(
            "fact_status IN ('supported','contradicted','disputed','missing','unknown')",
            name="ck_reasoning_elements_fact_status",
        ),
        sa.CheckConstraint(
            "assessment IN ('satisfied','not_satisfied','uncertain','not_applicable')",
            name="ck_reasoning_elements_assessment",
        ),
        sa.CheckConstraint(
            "review_status IN ('pending','adopted','rejected','modified')",
            name="ck_reasoning_elements_review_status",
        ),
    )
    op.create_index("ix_reasoning_elements_snapshot", "reasoning_elements", ["snapshot_id"])
    op.create_index("ix_reasoning_elements_claim_sort", "reasoning_elements", ["claim_id", "sort_order"])
    op.create_index("ix_reasoning_elements_case_assessment", "reasoning_elements", ["case_id", "assessment"])
    op.create_index("ix_reasoning_elements_snapshot_review", "reasoning_elements", ["snapshot_id", "review_status"])

    op.create_table(
        "reasoning_fact_links",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("claim_id", sa.Integer(), nullable=False),
        sa.Column("element_id", sa.Integer(), nullable=False),
        sa.Column("fact_id", sa.Integer(), nullable=True),
        sa.Column("fact_version", sa.Integer(), nullable=False),
        sa.Column("fact_content_hash", sa.String(length=64), nullable=False),
        sa.Column("relation_type", sa.String(length=20), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["snapshot_id"], ["legal_reasoning_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["reasoning_claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["element_id"], ["reasoning_elements.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fact_id"], ["case_facts.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("element_id", "fact_id", "relation_type", name="uq_reasoning_fact_links_element_fact_relation"),
        sa.CheckConstraint("relation_type IN ('supports','contradicts','context')", name="ck_reasoning_fact_links_relation_type"),
        sa.CheckConstraint(
            "confidence IS NULL OR (confidence >= 0 AND confidence <= 1)",
            name="ck_reasoning_fact_links_confidence_range",
        ),
    )
    op.create_index("ix_reasoning_fact_links_snapshot", "reasoning_fact_links", ["snapshot_id"])
    op.create_index("ix_reasoning_fact_links_element", "reasoning_fact_links", ["element_id"])
    op.create_index("ix_reasoning_fact_links_fact", "reasoning_fact_links", ["fact_id"])
    op.create_index("ix_reasoning_fact_links_case_fact_version", "reasoning_fact_links", ["case_id", "fact_version"])

    op.create_table(
        "reasoning_issue_nodes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("snapshot_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("claim_id", sa.Integer(), nullable=False),
        sa.Column("element_id", sa.Integer(), nullable=True),
        sa.Column("parent_node_id", sa.Integer(), nullable=True),
        sa.Column("node_key", sa.String(length=120), nullable=False),
        sa.Column("node_type", sa.String(length=24), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("issue_type", sa.String(length=80), nullable=False),
        sa.Column("importance", sa.String(length=8), nullable=False, server_default="中"),
        sa.Column("review_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("projected_case_issue_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["snapshot_id"], ["legal_reasoning_snapshots.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["claim_id"], ["reasoning_claims.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["element_id"], ["reasoning_elements.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_node_id"], ["reasoning_issue_nodes.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["projected_case_issue_id"], ["case_issues.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("snapshot_id", "node_key", name="uq_reasoning_issue_nodes_snapshot_key"),
        sa.UniqueConstraint("projected_case_issue_id", name="uq_reasoning_issue_nodes_projected_issue"),
        sa.CheckConstraint(
            "node_type IN ('claim','threshold','element','defense','remedy','procedure')",
            name="ck_reasoning_issue_nodes_type",
        ),
        sa.CheckConstraint("importance IN ('高','中','低')", name="ck_reasoning_issue_nodes_importance"),
        sa.CheckConstraint(
            "review_status IN ('pending','adopted','rejected','modified')",
            name="ck_reasoning_issue_nodes_review_status",
        ),
    )
    op.create_index("ix_reasoning_issue_nodes_snapshot_parent", "reasoning_issue_nodes", ["snapshot_id", "parent_node_id"])
    op.create_index("ix_reasoning_issue_nodes_case_review", "reasoning_issue_nodes", ["case_id", "review_status"])
    op.create_index("ix_reasoning_issue_nodes_claim_sort", "reasoning_issue_nodes", ["claim_id", "sort_order"])
    op.create_index("ix_reasoning_issue_nodes_projected_issue", "reasoning_issue_nodes", ["projected_case_issue_id"])


def downgrade() -> None:
    op.drop_index("ix_reasoning_issue_nodes_projected_issue", table_name="reasoning_issue_nodes")
    op.drop_index("ix_reasoning_issue_nodes_claim_sort", table_name="reasoning_issue_nodes")
    op.drop_index("ix_reasoning_issue_nodes_case_review", table_name="reasoning_issue_nodes")
    op.drop_index("ix_reasoning_issue_nodes_snapshot_parent", table_name="reasoning_issue_nodes")
    op.drop_table("reasoning_issue_nodes")

    op.drop_index("ix_reasoning_fact_links_case_fact_version", table_name="reasoning_fact_links")
    op.drop_index("ix_reasoning_fact_links_fact", table_name="reasoning_fact_links")
    op.drop_index("ix_reasoning_fact_links_element", table_name="reasoning_fact_links")
    op.drop_index("ix_reasoning_fact_links_snapshot", table_name="reasoning_fact_links")
    op.drop_table("reasoning_fact_links")

    op.drop_index("ix_reasoning_elements_snapshot_review", table_name="reasoning_elements")
    op.drop_index("ix_reasoning_elements_case_assessment", table_name="reasoning_elements")
    op.drop_index("ix_reasoning_elements_claim_sort", table_name="reasoning_elements")
    op.drop_index("ix_reasoning_elements_snapshot", table_name="reasoning_elements")
    op.drop_table("reasoning_elements")

    op.drop_index("ix_reasoning_claims_case_type", table_name="reasoning_claims")
    op.drop_index("ix_reasoning_claims_snapshot_review", table_name="reasoning_claims")
    op.drop_index("ix_reasoning_claims_case_snapshot", table_name="reasoning_claims")
    op.drop_table("reasoning_claims")

    op.drop_index("ix_legal_reasoning_snapshots_work_unit", table_name="legal_reasoning_snapshots")
    op.drop_index("ix_legal_reasoning_snapshots_case_input_hash", table_name="legal_reasoning_snapshots")
    op.drop_index("ix_legal_reasoning_snapshots_case_adopted", table_name="legal_reasoning_snapshots")
    op.drop_index("ix_legal_reasoning_snapshots_case_status", table_name="legal_reasoning_snapshots")
    op.drop_table("legal_reasoning_snapshots")
