"""案件证据表：由材料生成证据，梳理证据、事实、争点的对应关系，并提示证据缺口。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models, schemas
from ..agents.evidence_agent import generate_evidences_with_llm
from ..utils import from_json, log_event
from .counsel_facts import history_scope
from .evidence_cards import digest, edition
from .material_scope import source_documents
from .repository_index import matches


def list_evidences(db: Session, case_id: int) -> list[models.Evidence]:
    return db.query(models.Evidence).filter(models.Evidence.case_id == case_id).all()


def _edited_by_lawyer(db: Session, case_id: int) -> list[models.Evidence]:
    """编号可能重用，所以只认条目生成以后的修改记录。"""
    edits = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case_id,
            models.WorkflowEvent.event_type == "evidence_updated",
        )
        .order_by(models.WorkflowEvent.id)
    )
    edited_at = {}
    for event in edits:
        payload = from_json(event.payload_json, {})
        edited_at[payload.get("evidence_id")] = (
            event.created_at,
            payload.get("evidence_created_at"),
        )

    def changed(evidence):
        if evidence.id not in edited_at:
            return False
        when, created = edited_at[evidence.id]
        # On Windows two inserts can share a clock tick. Legacy events
        # cannot establish that a same-tick reused identifier is the same row.
        if created is None:
            return when > evidence.created_at
        return created == evidence.created_at.isoformat()

    linked = {
        x.evidence_id for x in db.query(models.IssueEvidencePosition).filter_by(case_id=case_id)
    }
    return [
        evidence
        for evidence in list_evidences(db, case_id)
        if evidence.id in linked or changed(evidence)
    ]


def regenerate_evidences(db: Session, case: models.Case) -> list[models.Evidence]:
    """按当前材料重新整理：律师改过的条目原样保留，其余换成新的。"""
    case_id = case.id  # 提交后案件对象会过期，先记下编号，免得为它再查一次
    documents = db.query(models.Document).filter(models.Document.case_id == case_id).all()
    documents = source_documents(documents)
    # Run the Evidence Analysis Skill (LLM-backed, versioned, audited).
    generated = generate_evidences_with_llm(db, case, documents)
    kept = _edited_by_lawyer(db, case_id)
    kept_names = {evidence.name for evidence in kept}
    db.query(models.Evidence).filter(
        models.Evidence.case_id == case_id,
        models.Evidence.id.not_in([evidence.id for evidence in kept]),
    ).delete()
    added = [item for item in generated if item["name"] not in kept_names]
    for item in added:
        db.add(models.Evidence(case_id=case_id, **item))
    case.status = "evidence_ready"
    log_event(
        db,
        case_id,
        "evidence_generated",
        "证据表已生成",
        {"count": len(kept) + len(added), "skill": "evidence_analysis_skill_v1"},
    )
    db.commit()
    return list_evidences(db, case_id)


def update_evidence(
    db: Session, evidence: models.Evidence, payload: schemas.EvidenceUpdate
) -> models.Evidence:
    for key, val in payload.model_dump(exclude_unset=True).items():
        setattr(evidence, key, val)
    log_event(
        db,
        evidence.case_id,
        "evidence_updated",
        "律师更新证据信息",
        {"evidence_id": evidence.id, "evidence_created_at": evidence.created_at.isoformat()},
    )
    db.commit()
    db.refresh(evidence)
    return evidence


def _is_linked(issue: models.CaseIssue, fact: models.CaseFact, fact_text: str) -> bool:
    """先认争点上写明的关联，没有写明再看标题里有没有这类事实。"""
    if str(fact.id) in {str(value) for value in from_json(issue.related_fact_ids, [])}:
        return True
    if any(
        text and (text in fact_text or fact_text in text)
        for text in from_json(issue.related_facts, [])
    ):
        return True
    return fact.category in issue.title


def build_proof_chain(db: Session, case_id: int) -> list[dict]:
    """按「证据、事实、争点」三层串联；没有写明的关联靠文字重合推断，只作提示。"""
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
        linked = [
            {"issue_id": issue.id, "issue_title": issue.title}
            for issue in issues
            if _is_linked(issue, fact, fact_text)
        ]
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


def relation_basis(issue, e):
    return digest(
        [
            matches.issue_key(issue),
            e.id,
            e.name,
            e.category,
            e.strength,
            e.fact_to_prove,
            e.source_document,
            e.notes,
            str(e.created_at),
        ]
    )


def relate(db, case_id, issue_id, evidence_id, body):
    from fastapi import HTTPException

    issue = (
        db.query(models.CaseIssue)
        .filter_by(id=issue_id, case_id=case_id, status="人工确认")
        .first()
    )
    ev = db.query(models.Evidence).filter_by(id=evidence_id, case_id=case_id).first()
    if not issue or not ev:
        raise HTTPException(404, "未找到本案已确认争点或证据")
    basis = relation_basis(issue, ev)
    if basis != body.basis:
        raise HTTPException(409, "材料或争点已更新，请刷新后复核")
    link = db.get(models.IssueEvidencePosition, (issue.id, ev.id))
    if link and link.case_id != case_id:
        db.delete(link)
        db.flush()
        link = None
    if body.direction == "none":
        if link:
            db.delete(link)
    else:
        if not link:
            link = models.IssueEvidencePosition(
                case_id=case_id, issue_id=issue.id, evidence_id=ev.id
            )
            db.add(link)
        link.basis = basis
        link.direction = body.direction
        link.note = body.note
    log_event(
        db,
        case_id,
        "evidence_position",
        "复核争点与材料关联",
        {
            "issue_id": issue_id,
            "evidence_id": evidence_id,
            "direction": body.direction,
            "basis": basis,
            "note": body.note,
        },
    )
    db.commit()
    return {"saved": True}


def _reviewed_matches(db, case_id):
    # Only the latest review can support a current issue. A withdrawal or
    # replaced index invalidates the association without rewriting history.
    from .repository_index import history_evidence

    mapped = {}
    for source in (matches, history_evidence):
        for item in source.rows_for(db, case_id).filter_by(status="confirmed"):
            _append_reviewed(source, item, mapped, source is history_evidence)
    return mapped


def _append_reviewed(source, item, mapped, history):
    rev = max(item.reviews, key=lambda r: r.id, default=None)
    if not rev or rev.decision != "confirmed":
        return
    try:
        payload = from_json(item.payload, {})
        selection = payload["explanation_reviews"][str(rev.id)]
        issue = selection.get("issue")
        if not issue:
            return
        card = edition(source.verify(item, payload))
        if (card["sha256"], card["tip"]) != (selection["sha256"], selection["tip"]) or issue[
            "direction"
        ] not in {"supports", "refutes", "pending"}:
            return
        extra = {}
        if history:
            extra = {"card_id": "S28", "scope": history_scope(payload, selection)["scope"]}
        mapped.setdefault(issue["key"], []).append(
            {
                "artifact_id": item.id,
                "review_id": rev.id,
                "version": card["sha256"],
                "name": item.title,
                "direction": issue["direction"],
                "note": rev.note,
                **extra,
            }
        )
    except (OSError, KeyError, AttributeError, ValueError, TypeError, IndexError):
        # A damaged or stale archive does not count as a supporting material.
        return


def find_evidence_gaps(db: Session, case_id: int, *, reviewed_issues=None) -> list[dict]:
    issues = reviewed_issues
    if issues is None:
        issues = db.query(models.CaseIssue).filter_by(case_id=case_id, status="人工确认").all()
    if not issues:
        return []
    evidences = list_evidences(db, case_id)
    by_pair = {
        (p.issue_id, p.evidence_id): p
        for p in db.query(models.IssueEvidencePosition).filter_by(case_id=case_id)
    }
    code = _reviewed_matches(db, case_id)
    gaps = []
    for issue in issues:
        issue_text = f"{issue.title} {issue.description or ''} {issue.analysis_hint or ''}"
        links = []
        relevant = []
        for e in evidences:
            basis = relation_basis(issue, e)
            position = by_pair.get((issue.id, e.id))
            stale = bool(position and position.basis != basis)
            direction = "pending" if stale else position.direction if position else "none"
            links.append(
                {
                    "evidence_id": e.id,
                    "basis": basis,
                    "direction": direction,
                    "stale": stale,
                    "note": position.note if position and not stale else "",
                }
            )
            if direction == "supports":
                relevant.append(e)
        matches_for_issue = code.get(matches.issue_key(issue), [])
        all_rows = links + matches_for_issue
        supported = sum(e["direction"] == "supports" for e in all_rows)
        refuted = sum(e["direction"] == "refutes" for e in all_rows)
        pending = sum(e["direction"] == "pending" for e in all_rows)
        missing = []
        if not supported:
            missing.append("尚无人工关联的支持材料")
        for terms, title in [
            (("合同",), "书面合同原件"),
            (("解除", "通知"), "解除通知或沟通记录"),
            (("工资", "流水"), "工资发放记录"),
            (("损失", "金额", "赔偿"), "损失计算依据"),
        ]:
            if any(t in issue_text for t in terms) and not any(
                t in e.name + e.fact_to_prove for t in terms for e in relevant
            ):
                missing.append(title)
        weak = [e.name for e in relevant if e.strength in ("weak", "low")]
        if refuted:
            tip = "存在反向材料，请逐项回应其证明范围。"
        elif pending:
            tip = "材料关联尚待复核，请确认支持方向与出处。"
        elif not supported:
            tip = "未关联支持材料。请先核对材料与本争点的关系。"
        elif missing or weak:
            tip = "已有支持材料，请核对缺项或补强薄弱环节。"
        else:
            tip = "已有人工关联的支持材料。请逐项确认是否覆盖待证事实。"
        gaps.append(
            {
                "issue_id": issue.id,
                "issue_title": issue.title,
                "relevant_evidence_count": supported + refuted,
                "strong_count": sum(e.strength == "high" for e in relevant),
                "medium_count": sum(e.strength == "medium" for e in relevant),
                "weak_evidence": weak,
                "missing_evidence": missing,
                "suggestion": tip,
                "supports": supported,
                "refutes": refuted,
                "pending": pending,
                "positions": links,
                "matches": matches_for_issue,
            }
        )
    return gaps
