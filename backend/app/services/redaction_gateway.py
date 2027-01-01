"""Build the only material payload that may be sent to an external LLM.

The redaction review UI deliberately remains separate from the workflow.  This
module is the server-side boundary that joins them: it refuses raw, stale,
unconfirmed, or unsupported material before a structured model task starts.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from .. import models
from .redaction import RedactionService


class RedactionInputRequiredError(RuntimeError):
    """Raised when a case has no safe material payload for an external model."""

    def __init__(self, message: str, *, code: str = "NO_CONFIRMED_REDACTION"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class RedactedMaterialInput:
    text: str
    references: list[dict[str, object]]
    documents: tuple[str, ...] = ()


@dataclass(frozen=True)
class RedactedFactInput:
    id: int
    case_id: int
    work_unit_id: int | None
    category: str
    ai_fact: str
    human_fact: str
    source_document: str
    status: str
    confidence: str
    material_version: int
    fact_version: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RedactedIssueInput:
    id: int
    case_id: int
    work_unit_id: int | None
    title: str
    description: str
    analysis_hint: str
    issue_type: str
    elements_json: str
    burden_of_proof_json: str
    source: str
    status: str
    importance: str
    related_facts: str
    related_fact_ids: str
    fact_version: int
    issue_version: int
    created_at: datetime
    updated_at: datetime


def document_text_checksum(document: models.Document) -> str:
    return hashlib.sha256((document.raw_text or "").encode("utf-8")).hexdigest()


def confirmed_redacted_material(db: Session, case: models.Case) -> RedactedMaterialInput:
    """Return confirmed current redacted text for every material in a case.

    A material with no text is intentionally not ignored.  It may be a scanned
    PDF or image-only upload, and silently skipping it would make a failed
    redaction look like a clean source.
    """

    documents = (
        db.query(models.Document)
        .filter(models.Document.case_id == case.id)
        .order_by(models.Document.id.asc())
        .all()
    )
    from .material_scope import source_documents

    documents = source_documents(documents)
    if not documents:
        if (case.raw_facts or "").strip():
            raise RedactionInputRequiredError(
                "案件原始事实尚未纳入材料脱敏。请先在“材料与脱敏”中将其加入并确认脱敏版本。",
                code="NO_CONFIRMED_REDACTION",
            )
        raise RedactionInputRequiredError("案件尚无可供外部模型使用的已确认脱敏文本。")

    documents_text: list[str] = []
    parts: list[str] = []
    references: list[dict[str, object]] = []
    blocked: list[str] = []
    for document in documents:
        name = document.original_filename or document.filename or f"材料 #{document.id}"
        if not (document.raw_text or "").strip():
            detail = document.extraction_error or "未提取到有效文本；不支持扫描件或图片文字识别"
            blocked.append(f"{name}：{detail}")
            continue

        current_checksum = document_text_checksum(document)
        record = (
            db.query(models.RedactionRecord)
            .filter(
                models.RedactionRecord.case_id == case.id,
                models.RedactionRecord.document_id == document.id,
            )
            .order_by(models.RedactionRecord.version.desc(), models.RedactionRecord.id.desc())
            .first()
        )
        if not record:
            blocked.append(f"{name}：尚未生成并确认脱敏版本")
            continue
        if record.source_checksum != current_checksum or record.status in {
            "stale",
            "superseded",
            "cancelled",
        }:
            raise RedactionInputRequiredError(
                f"{name}：原始文本已经变化或脱敏版本已失效",
                code="REDACTION_STALE",
            )
        if record.source_material_version != case.material_version:
            raise RedactionInputRequiredError(
                f"{name}：脱敏版本绑定的材料版本不是案件当前版本",
                code="REDACTION_SOURCE_VERSION_MISMATCH",
            )
        if record.status == "failed":
            raise RedactionInputRequiredError(
                f"{name}：脱敏识别失败，不能作为外部模型输入",
                code=record.error_code or "REDACTION_INPUT_INVALID",
            )
        if record.status != "confirmed" or record.analysis_mode != "redacted":
            raise RedactionInputRequiredError(
                f"{name}：脱敏版本尚未完成人工复核",
                code="REDACTION_NOT_REVIEWED",
            )
        if not (record.redacted_text or "").strip():
            raise RedactionInputRequiredError(
                f"{name}：脱敏副本为空，不能将其视为无敏感信息",
                code="REDACTION_INPUT_INVALID",
            )
        documents_text.append(record.redacted_text)
        parts.append(f"[D{len(documents_text):03d}]\n{record.redacted_text}")
        references.append(
            {
                "case_id": case.id,
                "document_id": document.id,
                "redaction_id": record.id,
                "redaction_version": record.version,
                "source_checksum": record.source_checksum,
                "source_material_version": record.source_material_version,
                "confirmed_at": record.confirmed_at.isoformat() if record.confirmed_at else None,
            }
        )

    if blocked:
        raise RedactionInputRequiredError("外部模型调用已阻止：" + "；".join(blocked))
    return RedactedMaterialInput(
        text="\n\n".join(parts), references=references, documents=tuple(documents_text)
    )


def _confirmed_replacements(
    db: Session,
    case: models.Case,
    references: Iterable[dict[str, object]],
) -> dict[str, str]:
    """Build transient replacements from the confirmed source material only.

    ``RedactionItem`` deliberately stores a one-way fingerprint instead of a
    second copy of the sensitive value.  The original value is read only from
    the protected document text and is never persisted or logged here.
    """

    replacement_map: dict[str, str] = {}
    record_ids = [int(item["redaction_id"]) for item in references]
    if not record_ids:
        return replacement_map
    records = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case.id,
            models.RedactionRecord.id.in_(record_ids),
            models.RedactionRecord.status == "confirmed",
            models.RedactionRecord.analysis_mode == "redacted",
        )
        .all()
    )
    for record in records:
        source_text = record.document.raw_text or ""
        for item in record.items:
            if item.action == "keep" or item.review_status in {"已驳回", "已移除", "已保留"}:
                continue
            source_value = source_text[item.start_offset : item.end_offset]
            if source_value and item.replacement:
                replacement_map[source_value] = item.replacement
    return replacement_map


def redact_derived_text_for_external_llm(
    db: Session,
    case: models.Case,
    value: str,
    *,
    redacted_input: RedactedMaterialInput,
) -> str:
    """Redact a reviewed fact or issue before it crosses the LLM boundary.

    Human review may legitimately retain original text in the local case record.
    Such text is never silently forwarded: known entities are replaced from the
    confirmed material mapping and any remaining high-risk deterministic match
    blocks the request until it is added to a material redaction review.
    """

    sanitized = value or ""
    replacements = _confirmed_replacements(db, case, redacted_input.references)
    for source_value, replacement in sorted(
        replacements.items(), key=lambda item: len(item[0]), reverse=True
    ):
        sanitized = sanitized.replace(source_value, replacement)

    remaining_high_risk = [
        candidate.entity_type
        for candidate in RedactionService().detect(sanitized)
        if candidate.risk_level in {"CRITICAL", "HIGH"}
    ]
    if remaining_high_risk:
        labels = "、".join(sorted(set(remaining_high_risk)))
        raise RedactionInputRequiredError(
            f"派生内容仍包含未经确认脱敏的高风险敏感信息：{labels}。请先将该文本作为材料纳入脱敏复核。",
            code="REDACTION_INPUT_INVALID",
        )
    return sanitized


def redacted_facts_for_external_llm(
    db: Session,
    case: models.Case,
    facts: Iterable[models.CaseFact],
    *,
    redacted_input: RedactedMaterialInput,
) -> list[RedactedFactInput]:
    """Return non-persistent fact copies safe to pass to an external model."""

    result: list[RedactedFactInput] = []
    for fact in facts:
        result.append(
            RedactedFactInput(
                id=fact.id,
                case_id=fact.case_id,
                work_unit_id=fact.work_unit_id,
                category=fact.category,
                ai_fact=redact_derived_text_for_external_llm(
                    db, case, fact.ai_fact or "", redacted_input=redacted_input
                ),
                human_fact=redact_derived_text_for_external_llm(
                    db, case, fact.human_fact or "", redacted_input=redacted_input
                ),
                source_document=redact_derived_text_for_external_llm(
                    db, case, fact.source_document or "", redacted_input=redacted_input
                ),
                status=fact.status,
                confidence=fact.confidence,
                material_version=fact.material_version,
                fact_version=fact.fact_version,
                created_at=fact.created_at,
                updated_at=fact.updated_at,
            )
        )
    return result


def redacted_issue_for_external_llm(
    db: Session,
    case: models.Case,
    issue: models.CaseIssue,
    *,
    redacted_input: RedactedMaterialInput,
) -> RedactedIssueInput:
    """Return a non-persistent issue copy safe to pass to an external model."""

    return RedactedIssueInput(
        id=issue.id,
        case_id=issue.case_id,
        work_unit_id=issue.work_unit_id,
        title=redact_derived_text_for_external_llm(
            db, case, issue.title or "", redacted_input=redacted_input
        ),
        description=redact_derived_text_for_external_llm(
            db, case, issue.description or "", redacted_input=redacted_input
        ),
        analysis_hint=redact_derived_text_for_external_llm(
            db, case, issue.analysis_hint or "", redacted_input=redacted_input
        ),
        issue_type=redact_derived_text_for_external_llm(
            db, case, issue.issue_type or "一般法律争点", redacted_input=redacted_input
        ),
        elements_json=redact_derived_text_for_external_llm(
            db, case, issue.elements_json or "[]", redacted_input=redacted_input
        ),
        burden_of_proof_json=redact_derived_text_for_external_llm(
            db, case, issue.burden_of_proof_json or "[]", redacted_input=redacted_input
        ),
        source=issue.source,
        status=issue.status,
        importance=issue.importance,
        related_facts=issue.related_facts,
        related_fact_ids=issue.related_fact_ids,
        fact_version=issue.fact_version,
        issue_version=issue.issue_version,
        created_at=issue.created_at,
        updated_at=issue.updated_at,
    )
