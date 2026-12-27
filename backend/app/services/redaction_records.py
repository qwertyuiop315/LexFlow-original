"""脱敏版本的生成与修订：检测敏感项、沿用案件内的代称、从已确认版本另起修订。"""

from __future__ import annotations

import json
import logging

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..clock import utc_now
from ..utils import to_json
from .decision_traces import record_human_trace
from .llm.gateway import LLMGateway
from .lookup import require_redaction
from .redaction import RedactionCandidate, RedactionService
from .redaction_gateway import document_text_checksum
from .versioning import advance_material_version

logger = logging.getLogger(__name__)


def list_redactions(db: Session, case_id: int) -> list[models.RedactionRecord]:
    return (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case_id,
        )
        .order_by(models.RedactionRecord.document_id.asc(), models.RedactionRecord.version.desc())
        .all()
    )


def ensure_current_redaction(record: models.RedactionRecord) -> None:
    if record.status == "failed":
        raise HTTPException(
            status_code=409, detail=record.error_message or "脱敏识别失败，请重新检测"
        )
    if (
        record.status in {"stale", "superseded", "cancelled"}
        or document_text_checksum(record.document) != record.source_checksum
    ):
        raise HTTPException(status_code=409, detail="原始材料已变化，请重新检测并确认新的脱敏版本")
    if record.source_material_version != record.case.material_version:
        raise HTTPException(
            status_code=409, detail="案件材料版本已经变化，请基于当前材料重新检测脱敏"
        )


def require_current_redaction(db: Session, redaction_id: int) -> models.RedactionRecord:
    """取出可以继续编辑或确认的版本；材料变化后旧版本一律拒绝，避免确认到过期内容。"""
    record = require_redaction(db, redaction_id)
    ensure_current_redaction(record)
    return record


def redaction_candidates(items: list[models.RedactionItem]) -> list[RedactionCandidate]:
    return [
        RedactionCandidate(
            entity_type=item.entity_type,
            start_offset=item.start_offset,
            end_offset=item.end_offset,
            replacement=item.replacement,
            action=item.action,
            confidence=float(item.confidence or 0),
            rule_code=item.rule_code,
            original_fingerprint=item.original_fingerprint,
            canonical_entity_id=item.canonical_entity_id,
            risk_level=item.risk_level,
            detection_method=item.detection_method,
            requires_confirmation=bool(item.requires_confirmation),
        )
        for item in items
    ]


def refresh_redaction_preview(record: models.RedactionRecord) -> None:
    service = RedactionService()
    try:
        record.redacted_text = service.build_preview(
            record.document.raw_text or "", redaction_candidates(record.items)
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    record.updated_at = utc_now()


def case_subject_aliases(db: Session, case_id: int) -> dict[str, str]:
    """Reuse case-scoped aliases without reading or duplicating plaintext."""
    current_material_version = (
        db.query(models.Case.material_version)
        .filter(
            models.Case.id == case_id,
        )
        .scalar()
    )
    items = (
        db.query(models.RedactionItem)
        .join(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case_id,
            models.RedactionRecord.status.notin_(["superseded", "cancelled"]),
            models.RedactionRecord.source_material_version == current_material_version,
            models.RedactionItem.action == "consistent_alias",
        )
        .order_by(models.RedactionItem.updated_at.asc(), models.RedactionItem.id.asc())
        .all()
    )
    aliases: dict[str, str] = {}
    for item in items:
        if not item.replacement:
            continue
        aliases[item.original_fingerprint] = item.replacement
        if item.canonical_entity_id:
            aliases[item.canonical_entity_id] = item.replacement
    return aliases


def _detect_with_model(
    db: Session,
    service: RedactionService,
    source_text: str,
    subject_names: list[str],
    aliases: dict[str, str],
) -> list[RedactionCandidate]:
    doc_text = source_text[:20000]
    llm_messages = [
        {
            "role": "system",
            "content": (
                "你是法律文书隐私实体识别器。只提取原文中真实出现的自然人姓名和企业名称，"
                "不得把角色词、法院名称、政府机关或普通名词当作企业。输出严格 JSON。"
            ),
        },
        {
            "role": "user",
            "content": f"""识别以下法律文本中的实体并标注角色：

{doc_text}

输出格式：
{{"entities":[
  {{"text":"张三","type":"自然人姓名","role":"原告","confidence":0.9}},
  {{"text":"某科技公司","type":"企业名称","role":"被告","confidence":0.9}}
]}}
只返回JSON。""",
        },
    ]
    gateway = LLMGateway(db=db)
    llm_content, _ = gateway.generate(
        messages=llm_messages,
        task_type="redaction_llm_detection",
        json_schema={
            "type": "object",
            "properties": {
                "entities": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "text": {"type": "string"},
                            "type": {"type": "string", "enum": ["自然人姓名", "企业名称"]},
                            "role": {"type": "string"},
                            "confidence": {"type": "number"},
                        },
                        "required": ["text", "type", "confidence"],
                    },
                },
            },
            "required": ["entities"],
        },
    )
    llm_result = json.loads(llm_content)
    return service.detect_with_llm(
        source_text,
        llm_result,
        subject_names=subject_names,
        aliases=aliases,
    )


def create_redaction_record(
    db: Session,
    case: models.Case,
    document: models.Document,
    *,
    force: bool = False,
    detection_mode: str = "REGEX_ONLY",
) -> models.RedactionRecord:
    # REGEX_AND_LLM: run regex first, then attempt LLM semantic detection.
    # LLM detection is best-effort; failures keep the regex-only result.
    use_llm = detection_mode == "REGEX_AND_LLM"
    if not (document.raw_text or "").strip():
        raise HTTPException(
            status_code=422,
            detail=document.extraction_error or "未提取到有效文本；不支持扫描件或图片文字识别",
        )
    source_checksum = document_text_checksum(document)
    records = (
        db.query(models.RedactionRecord)
        .filter(
            models.RedactionRecord.case_id == case.id,
            models.RedactionRecord.document_id == document.id,
        )
        .order_by(models.RedactionRecord.version.desc())
        .all()
    )
    for previous in records:
        if previous.source_checksum != source_checksum and previous.status != "superseded":
            previous.status = "superseded"
            previous.updated_at = utc_now()
    current = next(
        (
            item
            for item in records
            if item.source_checksum == source_checksum and item.status != "superseded"
        ),
        None,
    )
    if current and not force:
        return current
    if current:
        current.status = "superseded"
        current.updated_at = utc_now()
    next_version = max((item.version for item in records), default=0) + 1
    service = RedactionService()
    subject_names = [case.claimant, case.employer]
    aliases = case_subject_aliases(db, case.id)
    candidates = service.detect(
        document.raw_text or "",
        subject_names=subject_names,
        aliases=aliases,
    )

    # Optional semantic enhancement.  The fast local detector always runs
    # first; AI is explicit because it adds latency and may cross a configured
    # external-model boundary.  Failure never discards the local result.
    if use_llm:
        try:
            candidates = _detect_with_model(
                db, service, document.raw_text or "", subject_names, aliases
            )
        except Exception as error:
            logger.warning(
                "Semantic redaction enhancement failed; local result retained case_id=%s document_id=%s error=%s",
                case.id,
                document.id,
                error.__class__.__name__,
            )

    record = models.RedactionRecord(
        case_id=case.id,
        document_id=document.id,
        source_checksum=source_checksum,
        version=next_version,
        status="detected",
        analysis_mode="redacted",
        detection_mode=detection_mode,
        policy="BALANCED",
        source_material_version=case.material_version,
    )
    db.add(record)
    db.flush()
    for candidate in candidates:
        db.add(
            models.RedactionItem(
                redaction_id=record.id,
                entity_type=candidate.entity_type,
                canonical_entity_id=candidate.canonical_entity_id,
                risk_level=candidate.risk_level,
                detection_method=candidate.detection_method,
                requires_confirmation=candidate.requires_confirmation,
                start_offset=candidate.start_offset,
                end_offset=candidate.end_offset,
                replacement=candidate.replacement,
                action=candidate.action,
                confidence=candidate.confidence,
                rule_code=candidate.rule_code,
                review_status="待确认",
                original_fingerprint=candidate.original_fingerprint,
            )
        )
    db.flush()
    refresh_redaction_preview(record)
    return record


def fork_confirmed_redaction(
    db: Session,
    record: models.RedactionRecord,
    *,
    reason: str,
    source: str,
) -> tuple[models.RedactionRecord, dict[int, int]]:
    """Create an editable revision without overwriting confirmed history."""
    if record.status != "confirmed":
        return record, {item.id: item.id for item in record.items}
    next_version = (
        db.query(models.RedactionRecord.version)
        .filter(
            models.RedactionRecord.case_id == record.case_id,
            models.RedactionRecord.document_id == record.document_id,
        )
        .order_by(models.RedactionRecord.version.desc())
        .limit(1)
        .scalar()
        or 0
    ) + 1
    revision = models.RedactionRecord(
        case_id=record.case_id,
        document_id=record.document_id,
        source_checksum=record.source_checksum,
        version=next_version,
        status="draft",
        redacted_text=record.redacted_text,
        analysis_mode="redacted",
        detection_mode=record.detection_mode,
        policy=record.policy,
        source_material_version=record.case.material_version,
    )
    db.add(revision)
    db.flush()
    item_ids: dict[int, int] = {}
    for item in record.items:
        cloned = models.RedactionItem(
            redaction_id=revision.id,
            entity_type=item.entity_type,
            canonical_entity_id=item.canonical_entity_id,
            risk_level=item.risk_level,
            detection_method=item.detection_method,
            requires_confirmation=item.requires_confirmation,
            start_offset=item.start_offset,
            end_offset=item.end_offset,
            replacement=item.replacement,
            action=item.action,
            confidence=item.confidence,
            rule_code=item.rule_code,
            review_status=item.review_status,
            original_fingerprint=item.original_fingerprint,
        )
        db.add(cloned)
        db.flush()
        item_ids[item.id] = cloned.id
    version_result = advance_material_version(
        db,
        record.case_id,
        reason=reason,
        source=source,
    )
    revision.source_material_version = version_result.new_version
    db.add(
        models.WorkflowEvent(
            case_id=record.case_id,
            event_type="redaction_revision_created",
            message="已从确认版本创建新的脱敏修订版本",
            payload_json=to_json(
                {
                    "parent_redaction_id": record.id,
                    "redaction_id": revision.id,
                    "version": revision.version,
                    "source": source,
                }
            ),
        )
    )
    return revision, item_ids


def invalidate_confirmed_redaction(
    db: Session,
    record: models.RedactionRecord,
    *,
    reason: str,
    source: str,
) -> None:
    """Make downstream material-derived outputs stale after a confirmed edit."""
    if record.status != "confirmed":
        return
    record.status = "draft"
    record.confirmed_at = None
    record.updated_at = utc_now()
    advance_material_version(
        db,
        record.case_id,
        reason=reason,
        source=source,
    )
    db.add(
        models.WorkflowEvent(
            case_id=record.case_id,
            event_type="redaction_invalidated",
            message="已确认脱敏版本发生变更，后续产物需要重新生成",
            payload_json=to_json(
                {"redaction_id": record.id, "version": record.version, "source": source}
            ),
        )
    )


def add_redaction_trace(
    db: Session,
    record: models.RedactionRecord,
    *,
    action: str,
    reason: str,
    item_id: int | None = None,
) -> None:
    record_human_trace(
        db,
        case_id=record.case_id,
        action=action,
        object_type="脱敏版本" if item_id is None else "脱敏项",
        object_id=item_id or record.id,
        ai_suggestion="系统脱敏检测结果（敏感原文不写入决策记录）",
        human_revision=f"脱敏版本 v{record.version} 的规则与确认状态已更新",
        reason=reason,
        tags=["脱敏", action],
    )
