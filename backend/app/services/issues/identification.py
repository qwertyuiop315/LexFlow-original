"""AI 争点识别：基于已确认事实的脱敏副本，生成待人工确认的争点建议。"""

from __future__ import annotations

import hashlib
import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ...agents.llm_provider import StructuredOutputError
from ...agents.p1_workflow import issue_identification
from ...presenters import serialize_fact
from ...utils import log_event, to_json
from ..current_versions import (
    current_facts,
    facts_are_confirmed,
    next_output_version,
    validate_related_fact_ids,
)
from ..redaction_gateway import (
    RedactionInputRequiredError,
    confirmed_redacted_material,
    redact_derived_text_for_external_llm,
    redacted_facts_for_external_llm,
)
from ..work_units.status import mark_redaction_input_blocked, mark_work_unit_failed


def discard_unreviewed_issue_suggestions(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> None:
    reviewed_issue_ids = {
        item[0]
        for item in db.query(models.DecisionTrace.object_id)
        .filter(
            models.DecisionTrace.case_id == case.id,
            models.DecisionTrace.object_type == "争点",
            models.DecisionTrace.action.in_(["修改", "确认"]),
            models.DecisionTrace.object_id.is_not(None),
        )
        .all()
    }
    stale_suggestions = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.case_id == case.id,
            models.CaseIssue.work_unit_id == unit.id,
            models.CaseIssue.issue_version == case.issue_version,
            models.CaseIssue.status == "AI建议",
        )
        .all()
    )
    for suggestion in stale_suggestions:
        if suggestion.id not in reviewed_issue_ids:
            db.delete(suggestion)
    db.flush()


def run_ai_issue_identification(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    if not facts_are_confirmed(db, case):
        raise HTTPException(status_code=400, detail="请先确认或驳回全部事实，再进入争点识别")
    facts = current_facts(db, case)
    try:
        redacted_input = confirmed_redacted_material(db, case)
        safe_facts = redacted_facts_for_external_llm(db, case, facts, redacted_input=redacted_input)
        safe_claims = redact_derived_text_for_external_llm(
            db, case, case.claims or "", redacted_input=redacted_input
        )
        safe_defenses = redact_derived_text_for_external_llm(
            db, case, case.defenses or "", redacted_input=redacted_input
        )
        safe_procedural_posture = case.procedural_posture or case.stage or ""
        issue_input_payload = {
            "facts": [serialize_fact(item) for item in safe_facts],
            "claims": safe_claims,
            "defenses": safe_defenses,
            "procedural_posture": safe_procedural_posture,
        }
        issue_input_hash = hashlib.sha256(to_json(issue_input_payload).encode("utf-8")).hexdigest()
        try:
            result = issue_identification(
                case,
                safe_facts,
                claims=safe_claims,
                defenses=safe_defenses,
                procedural_posture=safe_procedural_posture,
            )
        except TypeError as error:
            # Preserve compatibility with injected test/delivery adapters that still
            # implement the pre-P2 two-argument callable. Do not mask model errors.
            if "unexpected keyword argument" not in str(error):
                raise
            result = issue_identification(case, safe_facts)
    except RedactionInputRequiredError as error:
        return mark_redaction_input_blocked(db, case, unit, error)
    except StructuredOutputError as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            error,
            input_snapshot={
                "fact_version": case.fact_version,
                "claims": safe_claims,
                "defenses": safe_defenses,
                "procedural_posture": safe_procedural_posture,
                "redaction_versions": redacted_input.references,
                "input_hash": issue_input_hash,
                "provider_mode": None,
            },
        )
    try:
        for item in result.get("issues", []):
            item["related_fact_ids"] = validate_related_fact_ids(
                case, item.get("related_fact_ids") or [], db
            )
    except HTTPException as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            StructuredOutputError(error.detail, code="invalid_related_fact_ids", attempts=1),
        )
    discard_unreviewed_issue_suggestions(db, case, unit)
    for item in result.get("issues", []):
        db.add(
            models.CaseIssue(
                case_id=case.id,
                work_unit_id=unit.id,
                title=item.get("title") or "待确认争点",
                description=item.get("description") or "",
                analysis_hint=item.get("analysis_hint")
                or "围绕请求权基础、构成要件、举证责任和抗辩逐项核验。",
                source="AI建议",
                status="AI建议",
                importance=item.get("importance") or "中",
                issue_type=item.get("issue_type") or "一般法律争点",
                elements_json=to_json(item.get("elements") or []),
                burden_of_proof_json=to_json(item.get("burden_of_proof") or []),
                related_facts=to_json([]),
                related_fact_ids=to_json(item.get("related_fact_ids") or []),
                fact_version=case.fact_version,
                issue_version=case.issue_version,
            )
        )
    db.flush()
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="issue_identification",
        title="AI 争点识别",
        content=json.dumps(result, ensure_ascii=False, indent=2),
        meta_json=to_json({"structured": result, "llm": result.get("_llm", {})}),
        review_status="待复核",
        version=next_output_version(db, unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=to_json(
            {
                "fact_version": case.fact_version,
                "facts": [serialize_fact(item) for item in safe_facts],
                "claims": safe_claims,
                "defenses": safe_defenses,
                "procedural_posture": safe_procedural_posture,
                "redaction_versions": redacted_input.references,
                "input_hash": issue_input_hash,
                "provider_mode": result.get("_llm", {}).get("provider_mode"),
                "provider": result.get("_llm", {}).get("provider"),
            }
        ),
    )
    db.add(output)
    db.flush()
    unit.ai_output_id = output.id
    unit.version += 1
    unit.output_json = to_json(
        {"structured": result, "output_id": output.id, "issue_version": case.issue_version}
    )
    unit.status = "待人工复核"
    log_event(
        db,
        case.id,
        "issue_identification_generated",
        "AI 已生成争点建议，等待人工确认",
        {"issue_version": case.issue_version},
    )
    return unit
