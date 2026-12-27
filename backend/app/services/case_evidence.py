"""案件证据表：由材料生成证据，梳理证据、事实、争点的对应关系，并提示证据缺口。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..agents.evidence_agent import generate_evidences_with_llm
from ..utils import log_event
from .material_scope import source_documents


def list_evidences(db: Session, case_id: int) -> list[models.Evidence]:
    return db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()


def regenerate_evidences(db: Session, case: models.Case) -> list[models.Evidence]:
    """整表重建：重新生成会替换已有证据，包括人工改过的条目。"""
    case_id = case.id  # 提交后案件对象会过期，先记下编号，免得为它再查一次
    documents = db.query(models.Document).filter(models.Document.case_id == case_id).all()
    documents = source_documents(documents)
    db.query(models.Evidence).filter(models.Evidence.case_id == case_id).delete()
    # Run the Evidence Analysis Skill (LLM-backed, versioned, audited).
    generated = generate_evidences_with_llm(db, case, documents)
    for item in generated:
        db.add(models.Evidence(case_id=case_id, **item))
    case.status = "evidence_ready"
    db.commit()
    evidences = list_evidences(db, case_id)
    log_event(
        db,
        case_id,
        "evidence_generated",
        "证据表已生成",
        {"count": len(evidences), "skill": "evidence_analysis_skill_v1"},
    )
    return evidences


def update_evidence(
    db: Session, evidence_id: int, payload: schemas.EvidenceUpdate
) -> models.Evidence:
    evidence = db.query(models.Evidence).filter(models.Evidence.id == evidence_id).first()
    if not evidence:
        raise HTTPException(status_code=404, detail="未找到证据记录")
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(evidence, key, val)
    db.commit()
    db.refresh(evidence)
    log_event(
        db, evidence.case_id, "evidence_updated", "律师更新证据信息", {"evidence_id": evidence.id}
    )
    return evidence


def build_proof_chain(db: Session, case_id: int) -> list[dict]:
    """按「证据、事实、争点」三层串联；靠文字重合判断关联，结果只作提示。"""
    facts = (
        db.query(models.CaseFact)
        .filter(models.CaseFact.case_id == case_id, models.CaseFact.status == "已确认")
        .all()
    )
    evidences = list_evidences(db, case_id)
    issues = (
        db.query(models.CaseIssue)
        .filter(models.CaseIssue.case_id == case_id, models.CaseIssue.status == "人工确认")
        .all()
    )

    def _evidence_matches(
        name: str, fact_to_prove: str, fact_text: str, fact_keywords: set[str]
    ) -> bool:
        # Direct containment either way.
        if name and name in fact_text:
            return True
        if fact_to_prove and fact_to_prove in fact_text:
            return True
        # Keyword overlap: any slice of evidence text (>=2 han chars) present in fact.
        ev_terms = {term for term in (name + fact_to_prove).split("，") if len(term) >= 2}
        if fact_keywords & ev_terms:
            return True
        # fall back to any 2+ char substring shared between fact and evidence labels
        return any(kw in name + fact_to_prove for kw in fact_keywords)

    chain = []
    for fact in facts:
        fact_text = fact.human_fact or fact.ai_fact
        fact_keywords = {
            t for t in fact_text.replace("，", " ").replace("。", " ").split() if len(t) >= 2
        }
        supporting = []
        for ev in evidences:
            ev_text = f"{ev.name} {ev.fact_to_prove} {ev.notes or ''}"
            if _evidence_matches(ev.name, ev.fact_to_prove, fact_text, fact_keywords) or any(
                kw in ev_text for kw in fact_keywords
            ):
                supporting.append(
                    {
                        "evidence_id": ev.id,
                        "evidence_name": ev.name,
                        "strength": ev.strength,
                        "fact_to_prove": ev.fact_to_prove,
                    }
                )
        linked = []
        for issue in issues:
            related = issue.related_facts or []
            if fact_text in related or fact.category in issue.title:
                linked.append({"issue_id": issue.id, "issue_title": issue.title})
        chain.append(
            {
                "fact_id": fact.id,
                "fact_category": fact.category,
                "fact_text": fact_text,
                "supporting_evidence": supporting,
                "evidence_count": len(supporting),
                "strong_evidence_count": sum(1 for e in supporting if e["strength"] == "high"),
                "linked_issues": linked,
            }
        )
    return chain


def find_evidence_gaps(db: Session, case_id: int) -> list[dict]:
    """按已确认争点的用词推断该有哪些证据，列出缺少或偏弱的部分。"""
    issues = (
        db.query(models.CaseIssue)
        .filter(models.CaseIssue.case_id == case_id, models.CaseIssue.status == "人工确认")
        .all()
    )
    evidences = list_evidences(db, case_id)
    gaps = []
    for issue in issues:
        issue_text = f"{issue.title} {issue.description or ''} {issue.analysis_hint or ''}"
        relevant = [
            e
            for e in evidences
            if any(kw in e.name + e.fact_to_prove for kw in issue.title.split("对")[-1].split())
        ]
        if not relevant:
            relevant = evidences
        strong = sum(1 for e in relevant if e.strength == "high")
        medium = sum(1 for e in relevant if e.strength == "medium")
        weak = [e.name for e in relevant if e.strength in ("weak", "low")]
        missing = []
        if "合同" in issue_text and not any("合同" in e.name for e in evidences):
            missing.append("书面合同原件")
        if ("解除" in issue_text or "通知" in issue_text) and not any(
            "解除" in e.name or "通知" in e.name for e in evidences
        ):
            missing.append("解除通知或沟通记录")
        if "工资" in issue_text and not any(
            "工资" in e.name or "流水" in e.name for e in evidences
        ):
            missing.append("工资发放记录")
        if ("赔偿" in issue_text or "损失" in issue_text) and not any(
            "损失" in e.name or "金额" in e.name for e in evidences
        ):
            missing.append("损失计算依据")
        suggestion = ""
        if missing:
            suggestion = f"建议补充：{'、'.join(missing[:3])}"
        elif weak:
            suggestion = f"当前证据较弱：{'、'.join(weak[:2])}，建议补强"
        elif strong >= 2:
            suggestion = "当前证据链基本完整"
        else:
            suggestion = "建议继续收集相关证据材料"
        gaps.append(
            {
                "issue_id": issue.id,
                "issue_title": issue.title,
                "relevant_evidence_count": len(relevant),
                "strong_count": strong,
                "medium_count": medium,
                "weak_evidence": weak[:3],
                "missing_evidence": missing[:3],
                "suggestion": suggestion,
            }
        )
    return gaps
