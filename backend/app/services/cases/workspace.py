"""工作台汇总：把案件的材料、事实、争点、产出、留痕和流程状态一次读齐，只读不写。"""

from __future__ import annotations

from sqlalchemy.orm import Session

from ... import models, schemas
from ...presenters import (
    serialize_document,
    serialize_fact,
    serialize_issue,
    serialize_memory,
    serialize_output,
    serialize_trace,
    serialize_work_unit,
)
from ...utils import from_json
from ..current_versions import current_facts, current_issues
from ..facts.publishing import current_fact_publish_event
from ..issues.publishing import current_issue_publish_event
from ..legal_research import LegalResearchService
from ..workflow import (
    compare_and_log_workflow_states,
    compute_legacy_workflow_state,
    compute_workflow_state,
)
from ..workflow.stale import current_analysis_lineage


def describe_case(db: Session, case: models.Case) -> dict:
    outputs = (
        db.query(models.AIOutput)
        .filter(models.AIOutput.case_id == case.id)
        .order_by(models.AIOutput.created_at.desc())
        .all()
    )
    return {
        **schemas.CaseOut.model_validate(case).model_dump(mode="json"),
        "documents": [serialize_document(item) for item in case.documents],
        "evidences": case.evidences,
        "ai_outputs": [serialize_output(item, db) for item in outputs],
    }


def build_workspace(db: Session, case: models.Case) -> schemas.WorkspaceSchema:
    workflow_state = compute_workflow_state(db, case)
    old_state = compute_legacy_workflow_state(db, case)
    compare_and_log_workflow_states(case.id, old_state, workflow_state)
    outputs = (
        db.query(models.AIOutput)
        .filter(models.AIOutput.case_id == case.id)
        .order_by(models.AIOutput.created_at.desc())
        .all()
    )
    work_units = (
        db.query(models.WorkUnit)
        .filter(models.WorkUnit.case_id == case.id)
        .order_by(models.WorkUnit.sequence)
        .all()
    )
    facts = current_facts(db, case)
    issues = current_issues(db, case)
    traces = (
        db.query(models.DecisionTrace)
        .filter(models.DecisionTrace.case_id == case.id)
        .order_by(models.DecisionTrace.created_at.desc())
        .all()
    )
    candidates = []
    if work_units:
        candidates = (
            db.query(models.LegalMemory)
            .filter(models.LegalMemory.source_work_unit_id.in_([item.id for item in work_units]))
            .order_by(models.LegalMemory.created_at.desc())
            .all()
        )
    audit_events = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case.id,
        )
        .order_by(models.WorkflowEvent.id.desc())
        .limit(200)
        .all()
    )
    operation_ids: list[str] = []
    stale_reasons: list[str] = []
    for event in audit_events:
        payload = from_json(event.payload_json, {})
        operation_id = payload.get("operation_id")
        if isinstance(operation_id, str) and operation_id and operation_id not in operation_ids:
            operation_ids.append(operation_id)
        reason = payload.get("stale_reason")
        if isinstance(reason, str) and reason and reason not in stale_reasons:
            stale_reasons.append(reason)
    stale_reasons.extend(
        item.stale_reason
        for item in workflow_state.stale_outputs
        if item.stale_reason and item.stale_reason not in stale_reasons
    )
    _, current_analysis_digest = current_analysis_lineage(db, case)
    digests: dict[str, str | None] = {
        "material_digest": case.material_digest,
        "analysis_digest": current_analysis_digest,
        "report_digest": case.report_digest,
    }
    for output in outputs:
        snapshot = from_json(output.input_snapshot_json, {})
        for key in (
            "input_hash",
            "query_set_digest",
            "retrieval_digest",
            "analysis_digest",
            "report_digest",
        ):
            value = snapshot.get(key)
            if isinstance(value, str) and value and not digests.get(key):
                digests[key] = value
    return schemas.WorkspaceSchema(
        case=schemas.CaseOut.model_validate(case),
        documents=[serialize_document(item) for item in case.documents],
        evidences=[schemas.EvidenceOut.model_validate(item) for item in case.evidences],
        work_units=[serialize_work_unit(item) for item in work_units],
        facts=[serialize_fact(item) for item in facts],
        issues=[serialize_issue(item) for item in issues],
        ai_outputs=[serialize_output(item, db) for item in outputs],
        traces=[serialize_trace(item) for item in traces],
        memory_candidates=[serialize_memory(item) for item in candidates],
        legal_research=LegalResearchService(db).get_workspace(case)
        if case.workflow_mode == "ai_case"
        else None,
        facts_adopted=current_fact_publish_event(db, case, facts) is not None,
        issues_adopted=current_issue_publish_event(db, case, issues) is not None,
        workflow_state=workflow_state,
        audit=schemas.WorkspaceAuditSchema(
            versions=workflow_state.versions,
            digests={key: value for key, value in digests.items() if value},
            operation_ids=operation_ids,
            stale_reasons=stale_reasons,
        ),
    )
