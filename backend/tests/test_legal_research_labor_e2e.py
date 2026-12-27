from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_research.service import LegalResearchService
from tests.legal_research_helpers import add_research_case, publish_research


def test_labor_issue_support_plan_to_published_analysis_context() -> None:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    db: Session = sessionmaker(bind=engine)()
    try:
        case, issue = add_research_case(
            db,
            title="Demo 数据：违法解除劳动合同争议",
            text="【自然人_001】于2022年入职【企业_001】；企业于2025年3月发出解除通知，劳动者主张违法解除赔偿金。",
        )
        case.case_type = "劳动争议"
        issue.title = "用人单位解除劳动合同是否合法并应否支付赔偿金"
        issue.description = "审查劳动关系、解除事由、解除程序和违法解除责任。"
        issue.issue_type = "请求权与程序争点"
        issue.elements_json = '["劳动关系", "解除事由", "解除程序", "赔偿责任"]'
        issue.burden_of_proof_json = '["用人单位对解除事由及程序承担相应举证责任"]'
        db.commit()

        published, _, _ = publish_research(db, case, operation_prefix="labor-e2e")
        service = LegalResearchService(db)
        current_plan = max(published.support_plans, key=lambda item: item.version)
        slot_types = {slot.slot_type for slot in current_plan.slots}
        context_run, citations = service.analysis_context(case, issue.id)

        assert current_plan.review_status == "confirmed"
        assert {"claim_basis", "element", "procedure", "calculation"} <= slot_types
        assert current_plan.support_requirement == "required"
        assert service.serialize_support_plan(current_plan)["coverage_complete"] is True
        assert context_run.status == "published"
        assert context_run.published_version == 1
        assert citations
        assert all(item.support_slot_id is not None for item in citations)
        assert all(item.support_slot_title for item in citations)
        assert all("虚构" in item.title for item in citations)
    finally:
        db.close()
        engine.dispose()
