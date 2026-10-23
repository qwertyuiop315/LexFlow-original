"""add legal support planning and auditable source ranking

Revision ID: 0015_legal_research_intelligence
Revises: 0014_skill_audit
"""

from alembic import op
import sqlalchemy as sa


revision = "0015_legal_research_intelligence"
down_revision = "0014_skill_audit"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "legal_support_plans",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("support_requirement", sa.String(length=32), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("review_status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("review_reason", sa.Text(), nullable=True),
        sa.Column("reviewed_by", sa.String(length=120), nullable=True),
        sa.Column("skill_name", sa.String(length=120), nullable=False),
        sa.Column("skill_version", sa.String(length=40), nullable=False),
        sa.Column("prompt_version", sa.String(length=100), nullable=False),
        sa.Column("generation_mode", sa.String(length=24), nullable=False, server_default="llm"),
        sa.Column("input_digest", sa.String(length=64), nullable=False),
        sa.Column("output_digest", sa.String(length=64), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("version >= 1", name="ck_legal_support_plans_version_positive"),
        sa.CheckConstraint("support_requirement IN ('required','contextual','not_required')", name="ck_legal_support_plans_requirement"),
        sa.CheckConstraint("review_status IN ('pending','confirmed','modified','stale')", name="ck_legal_support_plans_review_status"),
        sa.CheckConstraint("generation_mode IN ('llm','deterministic')", name="ck_legal_support_plans_generation_mode"),
        sa.ForeignKeyConstraint(["run_id"], ["legal_research_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["case_issues.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", "issue_id", "version", name="uq_legal_support_plans_run_issue_version"),
    )
    op.create_index("ix_legal_support_plans_case_issue", "legal_support_plans", ["case_id", "issue_id"], unique=False)
    op.create_index("ix_legal_support_plans_run_review", "legal_support_plans", ["run_id", "review_status"], unique=False)

    op.create_table(
        "legal_support_slots",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column("case_id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=True),
        sa.Column("slot_key", sa.String(length=80), nullable=False),
        sa.Column("slot_type", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("suggested_terms_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("waived", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("waiver_reason", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.CheckConstraint("slot_type IN ('claim_basis','element','exception_defense','procedure','burden_of_proof','remedy','calculation')", name="ck_legal_support_slots_type"),
        sa.CheckConstraint("sort_order >= 0", name="ck_legal_support_slots_sort_nonnegative"),
        sa.ForeignKeyConstraint(["plan_id"], ["legal_support_plans.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["issue_id"], ["case_issues.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_id", "slot_key", name="uq_legal_support_slots_plan_key"),
    )
    op.create_index("ix_legal_support_slots_case_issue", "legal_support_slots", ["case_id", "issue_id"], unique=False)
    op.create_index("ix_legal_support_slots_plan_required", "legal_support_slots", ["plan_id", "required"], unique=False)

    with op.batch_alter_table("legal_search_queries") as batch_op:
        batch_op.add_column(sa.Column("support_slot_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("support_slot_key_snapshot", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("support_slot_title_snapshot", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("ranking_status", sa.String(length=24), nullable=False, server_default="not_run"))
        batch_op.add_column(sa.Column("ranking_prompt_version", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("ranking_input_digest", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("ranking_output_digest", sa.String(length=64), nullable=True))
        batch_op.create_foreign_key("fk_legal_search_queries_support_slot", "legal_support_slots", ["support_slot_id"], ["id"], ondelete="SET NULL")

    with op.batch_alter_table("issue_legal_citations") as batch_op:
        batch_op.add_column(sa.Column("ai_rank", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("ai_relevance", sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column("ai_reasoning", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("ai_support_direction", sa.String(length=24), nullable=True))
        batch_op.add_column(sa.Column("ai_limitations", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("ai_related_fact_ids_json", sa.Text(), nullable=False, server_default="[]"))
        batch_op.add_column(sa.Column("ai_recommendation_version", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("ai_recommendation_digest", sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("issue_legal_citations") as batch_op:
        batch_op.drop_column("ai_recommendation_digest")
        batch_op.drop_column("ai_recommendation_version")
        batch_op.drop_column("ai_related_fact_ids_json")
        batch_op.drop_column("ai_limitations")
        batch_op.drop_column("ai_support_direction")
        batch_op.drop_column("ai_reasoning")
        batch_op.drop_column("ai_relevance")
        batch_op.drop_column("ai_rank")

    with op.batch_alter_table("legal_search_queries") as batch_op:
        batch_op.drop_constraint("fk_legal_search_queries_support_slot", type_="foreignkey")
        batch_op.drop_column("ranking_output_digest")
        batch_op.drop_column("ranking_input_digest")
        batch_op.drop_column("ranking_prompt_version")
        batch_op.drop_column("ranking_status")
        batch_op.drop_column("support_slot_title_snapshot")
        batch_op.drop_column("support_slot_key_snapshot")
        batch_op.drop_column("support_slot_id")

    op.drop_index("ix_legal_support_slots_plan_required", table_name="legal_support_slots")
    op.drop_index("ix_legal_support_slots_case_issue", table_name="legal_support_slots")
    op.drop_table("legal_support_slots")
    op.drop_index("ix_legal_support_plans_run_review", table_name="legal_support_plans")
    op.drop_index("ix_legal_support_plans_case_issue", table_name="legal_support_plans")
    op.drop_table("legal_support_plans")
