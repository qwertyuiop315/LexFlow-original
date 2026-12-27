"""旧劳动争议模板流程：用预置内容生成分析、文书和风险提示，仅限劳动类的标准案件。"""

from __future__ import annotations

import re

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..agents.draft_agent import generate_draft
from ..agents.p0_workflow import analysis_content, mock_facts, mock_issues, structured_analysis
from ..agents.research_agent import generate_analysis
from ..agents.risk_agent import generate_risk
from ..presenters import serialize_fact, serialize_issue
from ..utils import from_json, log_event, to_json
from .work_units.provisioning import ensure_standard_work_units


def require_legacy_labor_template(case: models.Case) -> None:
    # These retained templates describe employment disputes. Do not let another
    # case type, or a current AI workflow, receive their preset labor findings.
    if case.workflow_mode == "ai_case" or not re.search(
        r"劳动|劳资|雇佣|\blabor\b|\bemployment\b", case.case_type or "", re.IGNORECASE
    ):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "LEGACY_LABOR_TEMPLATE_NOT_APPLICABLE",
                "message": "当前案件不适用旧劳动争议模板。请使用 AI 案件的事实确认、争点分析流程，或在法律文书工作台选择对应事项。",
            },
        )


def create_structured_output(
    db: Session,
    case: models.Case,
    unit: models.WorkUnit,
    title: str,
    supplementary_material: str = "",
) -> models.AIOutput:
    require_legacy_labor_template(case)
    issues = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id).all()
    payload = structured_analysis(case, issues)
    if supplementary_material:
        payload["next_evidence"].append(f"已收到补充材料：{supplementary_material}")
        payload["confidence"] = "0.78"
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="analysis",
        title=title,
        content=analysis_content(payload),
        meta_json=to_json({"structured": payload}),
        review_status="待复核",
    )
    db.add(output)
    db.flush()
    return output


def execute_template_work_unit(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    require_legacy_labor_template(case)
    documents = db.query(models.Document).filter(models.Document.case_id == case.id).all()
    source_document = documents[0].filename if documents else "案件摘要"
    unit.status = "分析中"
    payload: dict = {}

    if unit.code == "material_understanding":
        payload = {
            "summary": case.summary[:800] or "暂未上传材料，已基于案件登记信息创建理解任务。",
            "document_count": len(documents),
            "material_focus": ["劳动关系", "工资支付", "解除行为", "仲裁请求"],
        }
    elif unit.code == "fact_structuring":
        facts = db.query(models.CaseFact).filter(models.CaseFact.case_id == case.id).all()
        if not facts:
            for item in mock_facts(case, source_document):
                db.add(models.CaseFact(case_id=case.id, work_unit_id=unit.id, **item))
            db.flush()
            facts = db.query(models.CaseFact).filter(models.CaseFact.case_id == case.id).all()
        payload = {"facts": [serialize_fact(item) for item in facts]}
    elif unit.code == "issue_identification":
        issues = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id).all()
        if not issues:
            for item in mock_issues():
                db.add(models.CaseIssue(case_id=case.id, work_unit_id=unit.id, **item))
            db.flush()
            issues = db.query(models.CaseIssue).filter(models.CaseIssue.case_id == case.id).all()
        payload = {"issues": [serialize_issue(item) for item in issues]}
    elif unit.code in {"legal_research", "similar_case_analysis", "integrated_argument"}:
        title = {
            "legal_research": "AI 法律检索",
            "similar_case_analysis": "AI 类案分析",
            "integrated_argument": "AI 综合论证",
        }[unit.code]
        output = create_structured_output(db, case, unit, title)
        unit.ai_output_id = output.id
        payload = from_json(output.meta_json, {})
    elif unit.code == "document_generation":
        analysis = (
            db.query(models.AIOutput)
            .filter(
                models.AIOutput.case_id == case.id,
                models.AIOutput.output_type == "analysis",
            )
            .order_by(models.AIOutput.created_at.desc())
            .first()
        )
        draft = generate_draft(case, analysis.content if analysis else None, case.evidences)
        output = models.AIOutput(
            case_id=case.id,
            work_unit_id=unit.id,
            output_type="draft",
            title=draft["title"],
            content=draft["content"],
            meta_json=to_json(
                {"structured": {"核心结论": "劳动仲裁申请书初稿", "AI 置信度": "0.72"}}
            ),
            review_status="待复核",
        )
        db.add(output)
        db.flush()
        unit.ai_output_id = output.id
        payload = {"draft_ready": True, "output_id": output.id}
    elif unit.code == "human_review":
        payload = {"instruction": "请在事实、争点和分析视图中完成接受、修改或驳回。"}
    elif unit.code == "knowledge_deposition":
        payload = {"instruction": "批准工作单元后，可生成候选 Legal Memory。"}

    unit.output_json = to_json(payload)
    unit.status = (
        "待人工复核" if unit.code not in {"human_review", "knowledge_deposition"} else "待处理"
    )
    db.flush()
    log_event(
        db,
        case.id,
        "work_unit_completed",
        f"工作单元已生成：{unit.title}",
        {"work_unit_id": unit.id},
    )
    return unit


def run_standard_workflow(db: Session, case: models.Case) -> list[models.WorkUnit]:
    if case.workflow_mode == "ai_case":
        raise HTTPException(
            status_code=400, detail="AI 案件请按事实确认、争点确认和逐项分析顺序运行"
        )
    require_legacy_labor_template(case)
    units = ensure_standard_work_units(db, case)
    for unit in units:
        if unit.code not in {"human_review", "knowledge_deposition"}:
            execute_template_work_unit(db, case, unit)
    case.status = "review_ready"
    db.commit()
    return units


def run_analysis(db: Session, case: models.Case) -> models.AIOutput:
    require_legacy_labor_template(case)
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case.id).all()
    result = generate_analysis(case, evidences)
    output = models.AIOutput(
        case_id=case.id,
        output_type="analysis",
        title=result["title"],
        content=result["content"],
        meta_json=to_json({"rules": result["rules"]}),
    )
    case.status = "analysis_ready"
    db.add(output)
    db.commit()
    db.refresh(output)
    log_event(db, output.case_id, "analysis_generated", "AI 法律分析已生成")
    return output


def run_draft(db: Session, case: models.Case) -> models.AIOutput:
    require_legacy_labor_template(case)
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case.id).all()
    analysis = (
        db.query(models.AIOutput)
        .filter(
            models.AIOutput.case_id == case.id,
            models.AIOutput.output_type == "analysis",
        )
        .order_by(models.AIOutput.created_at.desc())
        .first()
    )
    result = generate_draft(case, analysis.content if analysis else None, evidences)
    output = models.AIOutput(
        case_id=case.id,
        output_type="draft",
        title=result["title"],
        content=result["content"],
    )
    case.status = "draft_ready"
    db.add(output)
    db.commit()
    db.refresh(output)
    log_event(db, output.case_id, "draft_generated", "劳动仲裁申请书初稿已生成")
    return output


def run_risk(db: Session, case: models.Case) -> models.AIOutput:
    require_legacy_labor_template(case)
    evidences = db.query(models.Evidence).filter(models.Evidence.case_id == case.id).all()
    result = generate_risk(case, evidences)
    output = models.AIOutput(
        case_id=case.id,
        output_type="risk",
        title=result["title"],
        content=result["content"],
    )
    db.add(output)
    db.commit()
    db.refresh(output)
    log_event(db, output.case_id, "risk_generated", "风险提示已生成")
    return output
