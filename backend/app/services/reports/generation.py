"""生成法律意见书草稿：汇总已确认事实、争点和已批准分析，不调用外部模型。"""

from __future__ import annotations

import hashlib

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ...presenters import serialize_issue
from ...skills.litigation.quality_review_v1 import (
    LegalAnalysisQualityContext,
    LegalAnalysisQualityReviewSkillV1,
)
from ...skills.runtime import SkillExecutionContext, SkillRuntime
from ...utils import from_json, log_event, to_json
from ..current_versions import (
    current_analysis_outputs,
    current_facts,
    current_issues,
    next_output_version,
)
from ..decision_traces import reviewed_output_content
from ..legal_opinion import build_formal_legal_opinion, inspect_legal_opinion
from ..legal_reasoning.context_builder import analysis_reasoning_is_stale
from ..legal_research.service import analysis_research_is_stale
from ..versioning import compute_analysis_digest
from ..work_units.status import reconcile_ai_case_workflow


def _published_legal_basis(db: Session, case: models.Case) -> list[str]:
    # Legal-basis section: derive from the current published research run's adopted sources.
    basis_lines: list[str] = []
    try:
        research_run = (
            db.query(models.LegalResearchRun)
            .filter(
                models.LegalResearchRun.case_id == case.id,
                models.LegalResearchRun.status == "published",
            )
            .order_by(models.LegalResearchRun.id.desc())
            .first()
        )
        if research_run:
            # Adopted citations belong to queries of this published run.
            adopted = (
                db.query(models.IssueLegalCitation)
                .join(
                    models.LegalSearchQuery,
                    models.IssueLegalCitation.query_id == models.LegalSearchQuery.id,
                )
                .join(
                    models.LegalSourceRecord,
                    models.IssueLegalCitation.source_record_id == models.LegalSourceRecord.id,
                )
                .filter(
                    models.LegalSearchQuery.run_id == research_run.id,
                    models.IssueLegalCitation.selection_status == "adopted",
                )
                .all()
            )
            seen_citation = set()
            for citation in adopted:
                src = citation.source
                key = f"{src.title}|{src.article_number}"
                if key in seen_citation:
                    continue
                seen_citation.add(key)
                basis_lines.append(
                    f"- {src.title}" + (f"（{src.article_number}）" if src.article_number else "")
                )
    except Exception:
        basis_lines = []
    return basis_lines


def generate_legal_report(db: Session, case: models.Case) -> models.AIOutput:
    reconcile_ai_case_workflow(db, case)
    if case.analysis_version <= 0:
        raise HTTPException(status_code=409, detail="请先正式发布当前法律分析集")
    facts = [item for item in current_facts(db, case) if item.status == "已确认"]
    issues = [
        item for item in current_issues(db, case) if item.status in {"人工确认", "分析中", "已完成"}
    ]
    analyses = [
        item
        for item in current_analysis_outputs(
            db,
            case,
            analysis_version=case.analysis_version,
        )
        if item.review_status in {"已接受", "已修改"}
        and not analysis_research_is_stale(db, item, case)
        and not analysis_reasoning_is_stale(db, item, case)
    ]
    if not facts or not issues or not analyses:
        raise HTTPException(
            status_code=400, detail="请先确认事实和争点，并至少批准一份当前版本的法律分析"
        )
    analyses_by_issue = {item.work_unit_id: item for item in analyses}
    sections = []
    for issue in issues:
        unit = db.query(models.WorkUnit).filter(models.WorkUnit.parent_issue_id == issue.id).first()
        output = analyses_by_issue.get(unit.id if unit else None)
        if output:
            sections.append(
                {
                    "issue": serialize_issue(issue),
                    "analysis": reviewed_output_content(db, output),
                    "analysis_version": output.version,
                }
            )
    if not sections:
        raise HTTPException(status_code=400, detail="尚无与当前确认争点对应的已批准分析")
    analysis_ids = sorted(item.id for item in analyses)
    analysis_digest = compute_analysis_digest(db, case.id, analysis_ids)
    redaction_references: list[dict] = []
    seen_redaction_ids: set[int] = set()
    analysis_next_actions: list[str] = []
    analysis_evidence_needs: list[str] = []
    for analysis in analyses:
        analysis_snapshot = from_json(analysis.input_snapshot_json, {})
        structured = from_json(analysis.meta_json, {}).get("structured", {})
        if isinstance(structured, dict):
            analysis_next_actions.extend(
                str(item).strip()
                for item in (structured.get("next_actions") or [])
                if str(item).strip()
            )
            analysis_evidence_needs.extend(
                str(item).strip()
                for item in (structured.get("evidence_needs") or [])
                if str(item).strip()
            )
        for reference in analysis_snapshot.get("redaction_versions", []):
            redaction_id = reference.get("redaction_id")
            if isinstance(redaction_id, int) and redaction_id not in seen_redaction_ids:
                seen_redaction_ids.add(redaction_id)
                redaction_references.append(reference)
    report = {
        "case_summary": case.summary,
        "fact_framework": [item.human_fact or item.ai_fact for item in facts],
        "issues": [serialize_issue(item) for item in issues],
        "issue_analyses": sections,
        "risk_summary": "请结合每项分析中的风险等级、反方观点和不确定事项综合判断。",
        "evidence_recommendations": list(dict.fromkeys(analysis_evidence_needs))[:8]
        or ["优先固定原始载体、完整沟通上下文、权利凭证、履行记录和金额计算资料。"],
        "next_actions": list(dict.fromkeys(analysis_next_actions))[:8]
        or [
            "核对各项证据的真实性、完整性与关联性。",
            "根据已批准分析整理请求、抗辩及证据目录。",
        ],
    }
    quality_sources: list[str] = []
    for analysis in analyses:
        for citation in from_json(analysis.meta_json, {}).get("legal_citations", []):
            source_id = citation.get("source_record_id") or citation.get("citation_id")
            if source_id is not None:
                quality_sources.append(str(source_id))
    evidence_gaps = [
        item.notes or f"{item.name}的证明力和原件状态待核验"
        for item in db.query(models.Evidence).filter(models.Evidence.case_id == case.id).all()
        if item.strength in {"low", "弱"}
    ]
    quality_execution = SkillRuntime().execute(
        LegalAnalysisQualityReviewSkillV1(),
        LegalAnalysisQualityContext(
            case_id=case.id,
            draft="\n".join(item["analysis"] for item in sections),
            facts=report["fact_framework"],
            issues=[item.title for item in issues],
            sources=quality_sources,
            evidence_gaps=evidence_gaps,
        ),
        runtime_context=SkillExecutionContext(case_id=case.id, db=db),
    )
    quality_review = quality_execution.output
    basis_lines = _published_legal_basis(db, case)

    content = build_formal_legal_opinion(
        case_title=case.title,
        claimant=case.claimant,
        respondent=case.employer,
        case_summary=report["case_summary"],
        facts=report["fact_framework"],
        issues=[{"title": issue.title, "description": issue.description} for issue in issues],
        legal_basis=basis_lines,
        analyses=[
            {
                "title": item["issue"]["title"],
                "analysis": item["analysis"],
            }
            for item in sections
        ],
        risk_summary=report["risk_summary"],
        recommendations=[
            *report["next_actions"],
            *report["evidence_recommendations"],
        ],
    )
    document_quality = inspect_legal_opinion(content)
    report_unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "legal_analysis_report",
        )
        .first()
    )
    if not report_unit:
        report_unit = models.WorkUnit(
            case_id=case.id,
            code="legal_analysis_report",
            title="法律分析报告",
            description="汇总已确认事实、争点和已批准法律分析。",
            sequence=db.query(models.WorkUnit).filter(models.WorkUnit.case_id == case.id).count()
            + 1,
            status="分析中",
        )
        db.add(report_unit)
        db.flush()
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=report_unit.id,
        output_type="legal_report",
        title="法律分析报告",
        content=content,
        meta_json=to_json(
            {
                "structured": report,
                "document_quality": {
                    "score": document_quality.score,
                    "issues": list(document_quality.issues),
                    "checks": dict(document_quality.checks),
                },
                "quality_review": (
                    {
                        "source_coverage": quality_review.source_coverage,
                        "element_coverage": quality_review.element_coverage,
                        "strongest_counterarguments": quality_review.strongest_counterarguments,
                        "weak_points": quality_review.weak_points,
                        "next_actions": quality_review.next_actions,
                        "publish_ready": quality_review.publish_ready,
                        "assessment": quality_review.assessment,
                    }
                    if quality_review
                    else {
                        "status": "blocked",
                        "error_code": quality_execution.invocation.error_code,
                    }
                ),
            }
        ),
        review_status="待复核",
        version=next_output_version(db, report_unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        analysis_version=case.analysis_version,
        report_version=0,
        input_snapshot_json=to_json(
            {
                "fact_version": case.fact_version,
                "issue_version": case.issue_version,
                "analysis_version": case.analysis_version,
                "analysis_digest": analysis_digest,
                "analysis_ids": analysis_ids,
                "redaction_versions": redaction_references,
                "input_hash": hashlib.sha256(
                    to_json(
                        {
                            "analysis_ids": analysis_ids,
                            "analysis_digest": analysis_digest,
                            "redaction_versions": redaction_references,
                        }
                    ).encode("utf-8")
                ).hexdigest(),
                "provider_mode": "LOCAL_DETERMINISTIC",
            }
        ),
    )
    db.add(output)
    db.flush()
    report_unit.ai_output_id = output.id
    report_unit.status = "已完成"
    report_unit.output_json = to_json({"structured": report, "output_id": output.id})
    log_event(
        db,
        case.id,
        "legal_report_generated",
        "已根据已批准分析生成法律分析报告",
        {"output_id": output.id},
    )
    return output


def create_legal_report(db: Session, case: models.Case) -> models.AIOutput:
    if case.workflow_mode != "ai_case":
        raise HTTPException(status_code=400, detail="该报告入口仅用于新建 AI 案件")
    output = generate_legal_report(db, case)
    db.commit()
    db.refresh(output)
    return output
