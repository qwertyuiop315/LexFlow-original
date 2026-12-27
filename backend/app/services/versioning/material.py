from __future__ import annotations

import hashlib
import json

from sqlalchemy.orm import Session

from ... import models
from ...utils import from_json, to_json
from .common import (
    ConcurrentVersionUpdateError,
    VersionAdvanceResult,
    advance_locked_version,
    lock_case,
)

MATERIAL_VERSION_EVENT = "MATERIAL_VERSION_ADVANCED"


def material_digest_payload(db: Session, case_id: int) -> list[dict[str, object]]:
    documents = (
        db.query(models.Document)
        .filter(models.Document.case_id == case_id)
        .order_by(models.Document.id)
        .all()
    )
    document_ids = [document.id for document in documents]
    latest_redactions: dict[int, models.RedactionRecord] = {}
    if document_ids:
        redactions = (
            db.query(models.RedactionRecord)
            .filter(
                models.RedactionRecord.case_id == case_id,
                models.RedactionRecord.document_id.in_(document_ids),
            )
            .order_by(
                models.RedactionRecord.document_id,
                models.RedactionRecord.version.desc(),
                models.RedactionRecord.id.desc(),
            )
            .all()
        )
        for redaction in redactions:
            latest_redactions.setdefault(redaction.document_id, redaction)

    return [
        {
            "document_id": document.id,
            "checksum": document.checksum or "",
            "processing_status": document.processing_status or "",
            "redaction_version": latest_redactions[document.id].version
            if document.id in latest_redactions
            else 0,
            "analysis_mode": latest_redactions[document.id].analysis_mode
            if document.id in latest_redactions
            else "",
            "redaction_status": latest_redactions[document.id].status
            if document.id in latest_redactions
            else "",
        }
        for document in documents
    ]


def compute_material_digest(db: Session, case_id: int) -> str:
    payload = material_digest_payload(db, case_id)
    canonical = json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def advance_material_version(
    db: Session,
    case_id: int,
    *,
    reason: str,
    source: str,
    operation_id: str | None = None,
) -> VersionAdvanceResult:
    """Advance material lineage inside the caller's active transaction."""
    case = lock_case(db, case_id)
    if operation_id:
        events = (
            db.query(models.WorkflowEvent)
            .filter(
                models.WorkflowEvent.case_id == case.id,
                models.WorkflowEvent.event_type == MATERIAL_VERSION_EVENT,
            )
            .order_by(models.WorkflowEvent.id.desc())
            .all()
        )
        for event in events:
            payload = from_json(event.payload_json, {})
            if payload.get("operation_id") == operation_id:
                current_digest = compute_material_digest(db, case.id)
                recorded_digest = payload.get("material_digest")
                if recorded_digest != current_digest:
                    raise ConcurrentVersionUpdateError(
                        f"Material operation {operation_id} was reused for a different material set"
                    )
                return VersionAdvanceResult(
                    case_id=case.id,
                    old_version=int(payload["old_version"]),
                    new_version=int(payload["new_version"]),
                    material_digest=recorded_digest or case.material_digest,
                )
    digest = compute_material_digest(db, case.id)
    result = advance_locked_version(
        db,
        case,
        "material_version",
        extra_values={"material_digest": digest},
    )
    fact_unit = (
        db.query(models.WorkUnit)
        .filter(
            models.WorkUnit.case_id == case.id,
            models.WorkUnit.code == "fact_extraction",
        )
        .first()
    )
    if fact_unit and fact_unit.status == "失败":
        failure = from_json(fact_unit.output_json, {})
        failure_code = str(
            ((failure.get("blocked") or failure.get("error") or {}).get("code")) or ""
        )
        input_version = (failure.get("input_snapshot") or {}).get("material_version")
        if failure_code in {
            "NO_CONFIRMED_REDACTION",
            "REDACTION_NOT_REVIEWED",
            "REDACTION_SOURCE_VERSION_MISMATCH",
            "REDACTION_STALE",
        } or (input_version is not None and int(input_version) != result.new_version):
            # Preserve the failure payload for audit, but do not present a
            # previous material version's error as the current task state.
            fact_unit.status = "需重新生成"
    for research_run in (
        db.query(models.LegalResearchRun)
        .filter(
            models.LegalResearchRun.case_id == case.id,
            models.LegalResearchRun.status.in_(
                {"draft", "awaiting_review", "running", "completed", "published"}
            ),
        )
        .all()
    ):
        research_run.status = "stale"
        research_run.phase = "stale"
        research_run.stale_reason = "material_version_changed"
        for query in research_run.queries:
            if query.status not in {"cancelled", "failed"}:
                query.status = "stale"
                query.phase = "stale"
        if research_run.work_unit_id:
            unit = (
                db.query(models.WorkUnit)
                .filter(models.WorkUnit.id == research_run.work_unit_id)
                .first()
            )
            if unit:
                unit.status = "已失效"
    # A case material version is global, while a redaction record is scoped to
    # one document. Carry forward the latest usable review record when its
    # source text hash is unchanged; a changed or newly added document still
    # blocks independently at the redaction gateway.
    documents = db.query(models.Document).filter(models.Document.case_id == case.id).all()
    document_by_id = {document.id: document for document in documents}
    redactions = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case.id,
        )
        .order_by(
            models.RedactionRecord.document_id,
            models.RedactionRecord.version.desc(),
            models.RedactionRecord.id.desc(),
        )
        .all()
    )
    latest_by_document: dict[int, models.RedactionRecord] = {}
    for redaction in redactions:
        latest_by_document.setdefault(redaction.document_id, redaction)
    for document_id, redaction in latest_by_document.items():
        document = document_by_id.get(document_id)
        if not document or redaction.status not in {"detected", "draft", "confirmed"}:
            continue
        source_checksum = hashlib.sha256((document.raw_text or "").encode("utf-8")).hexdigest()
        if redaction.source_checksum == source_checksum:
            redaction.source_material_version = result.new_version
    payload = {
        "old_version": result.old_version,
        "new_version": result.new_version,
        "reason": reason,
        "source": source,
    }
    if operation_id:
        payload.update(
            {
                "operation_id": operation_id,
                "material_digest": digest,
            }
        )
    event = models.WorkflowEvent(
        case_id=case.id,
        event_type=MATERIAL_VERSION_EVENT,
        message=f"材料版本已从 V{result.old_version} 推进至 V{result.new_version}",
        payload_json=to_json(payload),
    )
    db.add(event)
    db.flush()
    return result
