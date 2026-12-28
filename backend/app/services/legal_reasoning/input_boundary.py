from __future__ import annotations

from sqlalchemy.orm import Session

from ... import models
from .errors import INPUT_NOT_READY, LegalReasoningRuntimeError
from .hashing import canonical_hash, fact_content_hash
from .schemas import ReasoningInputContext, ReasoningInputFact


def _confirmed_redaction_digest(db: Session, case: models.Case) -> str | None:
    records = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case.id,
            models.RedactionRecord.source_material_version == case.material_version,
            models.RedactionRecord.status == "confirmed",
            models.RedactionRecord.analysis_mode == "redacted",
        )
        .order_by(models.RedactionRecord.document_id.asc(), models.RedactionRecord.version.asc())
        .all()
    )
    if not records:
        return None
    return canonical_hash(
        [
            {
                "redaction_id": record.id,
                "document_id": record.document_id,
                "version": record.version,
                "source_checksum": record.source_checksum,
                "source_material_version": record.source_material_version,
            }
            for record in records
        ]
    )


def assemble_reasoning_input(db: Session, case: models.Case) -> ReasoningInputContext:
    """Create the only payload accepted by the reasoning framework.

    This function intentionally never reads Case.raw_facts, Document.raw_text,
    party identity fields, or material text.
    """

    if case.workflow_mode != "ai_case":
        raise LegalReasoningRuntimeError(
            INPUT_NOT_READY,
            "Legal Reasoning Engine currently supports AI cases only.",
            details={"workflow_mode": case.workflow_mode},
        )
    if int(case.fact_version or 0) <= 0:
        raise LegalReasoningRuntimeError(INPUT_NOT_READY, "The case has no adopted fact version.")
    if not (case.case_type or "").strip():
        raise LegalReasoningRuntimeError(
            INPUT_NOT_READY, "Case type is required for server-side framework routing."
        )

    current_facts = (
        db.query(models.CaseFact)
        .filter(
            models.CaseFact.case_id == case.id,
            models.CaseFact.fact_version == case.fact_version,
        )
        .order_by(models.CaseFact.id.asc())
        .all()
    )
    if not current_facts:
        raise LegalReasoningRuntimeError(
            INPUT_NOT_READY, "The current adopted fact version contains no facts."
        )
    unconfirmed_ids = [fact.id for fact in current_facts if fact.status != "已确认"]
    if unconfirmed_ids:
        raise LegalReasoningRuntimeError(
            INPUT_NOT_READY,
            "The current fact version still contains facts that have not been confirmed.",
            details={"fact_ids": unconfirmed_ids},
        )
    stale_ids = [
        fact.id for fact in current_facts if fact.material_version != case.material_version
    ]
    if stale_ids:
        raise LegalReasoningRuntimeError(
            INPUT_NOT_READY,
            "The adopted facts do not match the current material version.",
            details={"fact_ids": stale_ids},
        )

    facts: list[ReasoningInputFact] = []
    for fact in current_facts:
        content = (fact.human_fact or fact.ai_fact or "").strip()
        if not content:
            raise LegalReasoningRuntimeError(
                INPUT_NOT_READY,
                "A confirmed fact has no reviewable content.",
                details={"fact_id": fact.id},
            )
        facts.append(
            ReasoningInputFact(
                id=fact.id,
                content=content,
                fact_version=fact.fact_version,
                content_hash=fact_content_hash(content),
            )
        )

    return ReasoningInputContext(
        case_id=case.id,
        case_type=case.case_type.strip(),
        claims=(case.claims or "").strip(),
        defenses=(case.defenses or "").strip(),
        procedural_posture=(case.procedural_posture or "").strip(),
        facts=facts,
        fact_version=case.fact_version,
        redaction_digest=_confirmed_redaction_digest(db, case),
    )
