"""AI 法律分析：针对一个已确认争点，用脱敏事实和已发布的法律依据生成分析。"""

from __future__ import annotations

import hashlib

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models
from ...agents.llm_provider import StructuredOutputError
from ...agents.p1_workflow import legal_analysis, render_analysis
from ...presenters import serialize_fact, serialize_issue
from ...utils import from_json, log_event, to_json
from ..current_versions import current_facts, next_output_version
from ..legal_reasoning.context_builder import (
    LegalReasoningContextBuilder,
    reasoning_context_for_external,
)
from ..legal_reasoning.errors import LegalReasoningRuntimeError
from ..legal_research import LegalResearchError, LegalResearchService
from ..redaction_gateway import (
    RedactionInputRequiredError,
    confirmed_redacted_material,
    redact_derived_text_for_external_llm,
    redacted_facts_for_external_llm,
    redacted_issue_for_external_llm,
)
from ..work_units.status import mark_redaction_input_blocked, mark_work_unit_failed


def run_ai_legal_analysis(
    db: Session, case: models.Case, unit: models.WorkUnit, supplementary_material: str = ""
) -> models.WorkUnit:
    issue = (
        db.query(models.CaseIssue)
        .filter(
            models.CaseIssue.id == unit.parent_issue_id,
            models.CaseIssue.case_id == case.id,
            models.CaseIssue.issue_version == case.issue_version,
        )
        .first()
    )
    if not issue or issue.status not in {"人工确认", "分析中", "已完成"}:
        raise HTTPException(status_code=400, detail="请先确认该争点，再运行法律分析")
    facts = [item for item in current_facts(db, case) if item.status == "已确认"]
    # Legal memory has no case-scoped redaction lineage yet. Keep it out of the
    # external prompt until a later phase can prove a memory is safe to share.
    memory_context: list[dict] = []
    if supplementary_material.strip():
        raise HTTPException(
            status_code=409,
            detail="补充文本必须先作为案件材料进入脱敏复核，不能直接发送给外部模型",
        )
    try:
        redacted_input = confirmed_redacted_material(db, case)
        safe_facts = redacted_facts_for_external_llm(db, case, facts, redacted_input=redacted_input)
        safe_issue = redacted_issue_for_external_llm(db, case, issue, redacted_input=redacted_input)
        reasoning_context = None
        reasoning_lineage = None
        if issue.source == "legal_reasoning":
            adopted_reasoning = LegalReasoningContextBuilder(db).build_for_issue(case, issue.id)
            safe_reasoning_json = redact_derived_text_for_external_llm(
                db,
                case,
                to_json(reasoning_context_for_external(adopted_reasoning)),
                redacted_input=redacted_input,
            )
            reasoning_context = from_json(safe_reasoning_json, {})
            reasoning_lineage = {
                "legal_reasoning_snapshot_id": adopted_reasoning.snapshot_id,
                "legal_reasoning_adopted_version": adopted_reasoning.adopted_version,
                "legal_reasoning_input_hash": adopted_reasoning.input_hash,
                "legal_reasoning_output_digest": adopted_reasoning.output_digest,
                "legal_reasoning_projection_digest": adopted_reasoning.projection_digest,
                "legal_reasoning_context_digest": adopted_reasoning.context_digest,
            }
        research_run, citation_contexts = LegalResearchService(db).analysis_context(case, issue.id)
        analysis_input_hash = hashlib.sha256(
            to_json(
                {
                    "facts": [serialize_fact(item) for item in safe_facts],
                    "issue": serialize_issue(safe_issue),
                    "reasoning_context": reasoning_context,
                    "legal_research_run_id": research_run.id,
                    "legal_research_digest": research_run.query_set_digest,
                    "citations": [item.model_dump(mode="json") for item in citation_contexts],
                }
            ).encode("utf-8")
        ).hexdigest()
        result = legal_analysis(
            case,
            safe_issue,
            safe_facts,
            memory_context,
            [item.model_dump(mode="json") for item in citation_contexts],
            supplementary_material,
            reasoning_context,
        )
    except LegalResearchError:
        raise
    except LegalReasoningRuntimeError as error:
        raise HTTPException(
            status_code=409,
            detail={"code": error.code, "message": str(error), "details": error.details},
        ) from error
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
                "issue_version": case.issue_version,
                "redaction_versions": redacted_input.references,
                "input_hash": analysis_input_hash,
                "provider_mode": None,
            },
        )
    snapshot = {
        "fact_version": case.fact_version,
        "issue_version": case.issue_version,
        "facts": [serialize_fact(item) for item in safe_facts],
        "issue": serialize_issue(safe_issue),
        "issue_id": issue.id,
        "legal_reasoning_context": reasoning_context,
        "legal_memory": memory_context,
        "supplementary_material": supplementary_material,
        "redaction_versions": redacted_input.references,
        "input_hash": analysis_input_hash,
        "provider_mode": result.get("_llm", {}).get("provider_mode"),
        "provider": result.get("_llm", {}).get("provider"),
        "legal_research_run_id": research_run.id,
        "legal_research_published_version": research_run.published_version,
        "legal_research_digest": research_run.query_set_digest,
        "query_ids": sorted({item.query_id for item in citation_contexts}),
        "citation_ids": sorted(item.citation_id for item in citation_contexts),
        "source_record_ids": sorted(item.source_record_id for item in citation_contexts),
        "source_content_hashes": {
            str(item.source_record_id): item.content_hash for item in citation_contexts
        },
        "validation_statuses": {
            str(item.source_record_id): item.validation_status for item in citation_contexts
        },
    }
    if reasoning_lineage:
        snapshot.update(reasoning_lineage)
    output = models.AIOutput(
        case_id=case.id,
        work_unit_id=unit.id,
        output_type="legal_analysis",
        title=f"法律分析：{issue.title}",
        content=render_analysis(result),
        meta_json=to_json(
            {
                "structured": result,
                "llm": result.get("_llm", {}),
                "legal_memory_matches": memory_context,
                "legal_citations": [item.model_dump(mode="json") for item in citation_contexts],
                "legal_reasoning_context": reasoning_context,
            }
        ),
        review_status="待复核",
        version=next_output_version(db, unit),
        material_version=case.material_version,
        fact_version=case.fact_version,
        issue_version=case.issue_version,
        input_snapshot_json=to_json(snapshot),
    )
    db.add(output)
    db.flush()
    unit.ai_output_id = output.id
    unit.output_json = to_json(
        {
            "structured": result,
            "output_id": output.id,
            "input_versions": {"facts": case.fact_version, "issues": case.issue_version},
        }
    )
    unit.status = "待人工复核"
    log_event(
        db,
        case.id,
        "legal_analysis_generated",
        f"已生成争点法律分析：{issue.title}",
        {"work_unit_id": unit.id, "version": output.version},
    )
    return unit
