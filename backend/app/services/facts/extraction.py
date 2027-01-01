"""AI 事实提取：只读取已确认的脱敏材料，生成待人工确认的事实草稿。"""

from __future__ import annotations

import hashlib
import json

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ...agents.llm_provider import StructuredOutputError
from ...agents.p1_workflow import fact_extraction
from ...utils import log_event, to_json
from ..current_versions import next_output_version
from ..redaction_gateway import RedactionInputRequiredError, confirmed_redacted_material
from ..work_units.status import mark_redaction_input_blocked, mark_work_unit_failed


def discard_unreviewed_fact_drafts(db: Session, case: models.Case, unit: models.WorkUnit) -> None:
    stale_drafts = (
        db.query(models.CaseFact)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.work_unit_id == unit.id,
            models.CaseFact.fact_version == case.fact_version,
            models.CaseFact.status == "待确认",
        )
        .all()
    )
    for draft in stale_drafts:
        if not draft.human_fact:
            db.delete(draft)
    db.flush()


def run_ai_fact_extraction(
    db: Session, case: models.Case, unit: models.WorkUnit
) -> models.WorkUnit:
    try:
        redacted_input = confirmed_redacted_material(db, case)
        if len(redacted_input.text) > 14000:
            raise HTTPException(
                409,
                detail={
                    "code": "LONG_READ_REQUIRED",
                    "message": "材料超过单次整理范围，请在事实整理中预估预算并分段阅卷。",
                },
            )
        result = fact_extraction(case, redacted_input.text)
    except RedactionInputRequiredError as error:
        return mark_redaction_input_blocked(db, case, unit, error)
    except StructuredOutputError as error:
        return mark_work_unit_failed(
            db,
            case,
            unit,
            error,
            input_snapshot={
                "material_version": case.material_version,
                "redaction_versions": redacted_input.references,
                "input_text_sha256": hashlib.sha256(
                    redacted_input.text.encode("utf-8")
                ).hexdigest(),
                "input_hash": hashlib.sha256(redacted_input.text.encode("utf-8")).hexdigest(),
                "provider_mode": None,
            },
        )
    return save_fact_drafts(db, case, unit, redacted_input, result)


def save_fact_drafts(db, case, unit, redacted_input, result):
    # A successful rerun replaces only untouched AI draft rows. Human-reviewed
    # facts remain part of the current version and are never silently removed.
    discard_unreviewed_fact_drafts(db, case, unit)

    case.summary = result.get("case_summary") or case.summary
    parties = result.get("parties", {})
    if case.claimant in {"", "待识别"}:
        case.claimant = parties.get("claimant") or case.claimant
    if case.employer in {"", "待识别"}:
        case.employer = parties.get("employer") or case.employer
    source_name = "现场输入或上传材料"
    anchored_facts = []
    for item in result.get("key_facts", []):
        fact = models.CaseFact(
            case_id=case.id,
            work_unit_id=unit.id,
            category=item.get("category") or "一般事实",
            ai_fact=item.get("content") or "",
            source_document=item.get("source") or source_name,
            confidence=item.get("confidence") or result.get("fact_confidence") or "中",
            material_version=case.material_version,
            fact_version=case.fact_version,
        )
        db.add(fact)
        if item.get("anchors"):
            anchored_facts.append((item, fact))
        for anchor in item.get("anchors", []):
            fact.sources.append(
                models.FactSource(
                    document_id=anchor["document_id"],
                    source_text=anchor["quote"],
                    start_offset=anchor.get("raw_start"),
                    end_offset=anchor.get("raw_end"),
                )
            )
    for item in result.get("pending_facts", []):
        db.add(
            models.CaseFact(
                case_id=case.id,
                work_unit_id=unit.id,
                category="待确认事项",
                ai_fact=item,
                source_document=source_name,
                confidence="待核验",
                material_version=case.material_version,
                fact_version=case.fact_version,
            )
        )
    db.flush()
    # A later run may produce identical words and first locator but different
    # supporting documents. Each quote set belongs to its own draft row.
    for item, fact in anchored_facts:
        item["fact_id"] = fact.id
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="fact_extraction",
        title="AI 事实提取",
        content=json.dumps(result, ensure_ascii=False, indent=2),
        meta_json=to_json({"structured": result, "llm": result.get("_llm", {})}),
        review_status="待复核",
        version=next_output_version(db, unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=to_json(
            {
                "material_version": case.material_version,
                "redaction_versions": redacted_input.references,
                "input_text_sha256": hashlib.sha256(
                    redacted_input.text.encode("utf-8")
                ).hexdigest(),
                "input_hash": hashlib.sha256(redacted_input.text.encode("utf-8")).hexdigest(),
                "provider_mode": result.get("_llm", {}).get("provider_mode"),
                **({"reading": result["reading"]} if "reading" in result else {}),
                "provider": result.get("_llm", {}).get("provider"),
            }
        ),
    )
    db.add(output)
    db.flush()
    unit.ai_output_id = output.id
    unit.version += 1
    unit.output_json = to_json(
        {"structured": result, "output_id": output.id, "fact_version": case.fact_version}
    )
    unit.status = "待人工复核"
    log_event(
        db,
        case.id,
        "fact_extraction_generated",
        "AI 已生成结构化事实，等待人工确认",
        {"fact_version": case.fact_version},
    )
    return unit
