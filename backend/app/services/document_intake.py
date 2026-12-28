"""材料入库：保存原件、解析文字、推进材料版本并生成脱敏版本，失败时清理已写的原件。"""

from __future__ import annotations

import hashlib
import logging
from contextlib import suppress
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import models
from ..agents.document_parser import parse_document
from ..clock import utc_now
from ..utils import from_json, log_event, to_json
from .decision_traces import record_human_trace
from .document_files import PreparedUpload, prepare_upload
from .lookup import require_case
from .redaction_records import create_redaction_record
from .storage import StorageError, StorageService, build_object_key, get_storage_service
from .versioning import advance_material_version

logger = logging.getLogger(__name__)


def require_storage() -> StorageService:
    """存储没配好是部署问题，不是材料问题：原因写进日志，给用户说清下一步。"""
    try:
        return get_storage_service()
    except StorageError as exc:
        logger.error("文件存储不可用：%s", exc)
        raise HTTPException(
            status_code=503,
            detail="文件存储还没有配置好，材料没有保存。请联系管理员检查存储设置后重新上传。",
        ) from exc


def _save_upload_failure_document(
    db: Session,
    case_id: int,
    prepared: PreparedUpload,
    storage_provider: str,
    message: str,
) -> models.Document:
    document = models.Document(
        case_id=case_id,
        filename=prepared.safe_filename,
        original_filename=prepared.original_filename,
        file_type=prepared.file_type,
        mime_type=prepared.mime_type,
        file_size=prepared.file_size,
        checksum=prepared.checksum,
        storage_provider=storage_provider,
        processing_status="upload_failed",
        raw_text="",
        parsed_json="{}",
        updated_at=utc_now(),
    )
    document.extraction_error = message[:1000]
    db.add(document)
    db.commit()
    db.refresh(document)
    return document


def persist_prepared_document(
    db: Session,
    case_id: int,
    prepared: PreparedUpload,
    storage: StorageService | None = None,
    operation_id: str | None = None,
    reviewed_text: str | None = None,
) -> models.Document:
    try:
        storage = storage or require_storage()
    except HTTPException:
        prepared.close()
        raise
    duplicate = (
        db.query(models.Document)
        .filter(
            models.Document.case_id == case_id,
            models.Document.checksum == prepared.checksum,
            models.Document.processing_status != "upload_failed",
        )
        .first()
    )
    if duplicate:
        prepared.close()
        raise HTTPException(
            status_code=409,
            detail=f"同一案件已上传相同文件：{duplicate.original_filename or duplicate.filename}",
        )

    document = models.Document(
        case_id=case_id,
        filename=prepared.safe_filename,
        original_filename=prepared.original_filename,
        file_type=prepared.file_type,
        mime_type=prepared.mime_type,
        file_size=prepared.file_size,
        checksum=prepared.checksum,
        storage_provider=storage.provider_name,
        processing_status="uploaded",
        raw_text="",
        parsed_json="{}",
        updated_at=utc_now(),
    )
    db.add(document)
    try:
        db.flush()
    except Exception as exc:
        db.rollback()
        prepared.close()
        raise HTTPException(status_code=500, detail="材料记录创建失败，未上传原始文件") from exc

    key = build_object_key(case_id, document.id, prepared.checksum, prepared.safe_filename)
    try:
        storage.put(key, prepared.stream, prepared.mime_type)
    except StorageError as exc:
        # A provider may finish writing and then fail while acknowledging the
        # upload. Deleting an absent key is safe for supported backends, so
        # always attempt compensation instead of relying on the local flag.
        with suppress(StorageError):
            storage.delete(key)
        db.rollback()
        _save_upload_failure_document(db, case_id, prepared, storage.provider_name, str(exc))
        prepared.close()
        raise HTTPException(
            status_code=502, detail="原始文件上传失败，材料记录已保留以便重试"
        ) from exc

    document.storage_key = key
    document.processing_status = "parsing"
    document.extraction_error = ""
    document.updated_at = utc_now()
    temporary: Path | None = None
    try:
        temporary = storage.download_to_temp(key, suffix=f".{prepared.file_type}")
        parsed = parse_document(temporary)
        parsed["parsed_json"]["file_name"] = prepared.original_filename
        if reviewed_text is not None:
            parsed["parsed_json"]["ocr_review"] = {
                "original_recognized_text": parsed["raw_text"],
                "reviewed_text": reviewed_text,
                "text_modified": reviewed_text != parsed["raw_text"],
                "source_sha256": prepared.checksum,
                "reviewed_at": utc_now().isoformat(),
            }
            parsed["raw_text"] = reviewed_text
        document.raw_text = parsed["raw_text"]
        document.parsed_json = to_json(parsed["parsed_json"])
        document.processing_status = "ready"
        document.extraction_error = ""
        document.updated_at = utc_now()
    except Exception as exc:
        document.processing_status = "parse_failed"
        document.extraction_error = f"文件解析失败：{exc}"[:1000]
        document.updated_at = utc_now()

    try:
        db.flush()
        advance_material_version(
            db,
            case_id,
            reason="新增并解析案件材料",
            source="document_upload",
            operation_id=operation_id,
        )
        if (document.raw_text or "").strip():
            case = require_case(db, case_id)
            create_redaction_record(db, case, document)
        db.commit()
        db.refresh(document)
    except Exception as exc:
        db.rollback()
        with suppress(StorageError):
            storage.delete(key)
        raise HTTPException(
            status_code=500, detail="材料事务保存失败，已回滚数据库并清理上传对象"
        ) from exc
    finally:
        prepared.close()
        if temporary:
            temporary.unlink(missing_ok=True)
    return document


def persist_upload(
    db: Session,
    case_id: int,
    upload: UploadFile,
    storage: StorageService | None = None,
    operation_id: str | None = None,
) -> models.Document:
    return persist_prepared_document(
        db,
        case_id,
        prepare_upload(upload),
        storage,
        operation_id=operation_id,
    )


def archive_upload(
    db: Session,
    case_id: int,
    file: UploadFile,
    *,
    operation_id: str | None,
    reviewed_text: str | None,
    source_sha256: str | None,
) -> models.Document:
    """带核对文字时必须同时给出原件指纹，确认归档的正是识别时用的那份文件。"""
    if source_sha256 is not None and reviewed_text is None:
        raise HTTPException(422, "核对文字不能为空")
    if reviewed_text is not None:
        # Browser multipart fields use CRLF even when the textarea and OCR use LF.
        # Canonicalize line endings before comparison and downstream redaction.
        reviewed_text = reviewed_text.replace("\r\n", "\n").replace("\r", "\n")
        if not source_sha256:
            raise HTTPException(422, "归档核对文字时必须提供原件 SHA-256")
        prepared = prepare_upload(file)
        if prepared.checksum != source_sha256:
            prepared.close()
            raise HTTPException(409, "归档原件与识别原件不一致")
        document = persist_prepared_document(
            db, case_id, prepared, operation_id=operation_id, reviewed_text=reviewed_text
        )
    else:
        document = persist_upload(db, case_id, file, operation_id=operation_id)
    log_event(
        db,
        case_id,
        "document_uploaded",
        f"已持久保存材料：{document.original_filename}",
        {"document_id": document.id, "processing_status": document.processing_status},
    )
    record_human_trace(
        db,
        case_id=case_id,
        action="核对并归档 OCR 材料" if reviewed_text is not None else "补充材料",
        object_type="材料",
        object_id=document.id,
        ai_suggestion=from_json(document.parsed_json, {})
        .get("ocr_review", {})
        .get("original_recognized_text", "无 AI 原始建议"),
        human_revision=reviewed_text if reviewed_text is not None else document.original_filename,
        reason="人工核对文字并归档原件" if reviewed_text is not None else "人工上传案件材料",
        tags=["材料", "OCR", "核对"] if reviewed_text is not None else ["材料", "上传"],
    )
    db.commit()
    return document


def materialize_case_facts(db: Session, case: models.Case) -> models.Document:
    """把案件里手工录入的原始事实存成一份材料，才能和上传文件走同一套脱敏确认。"""
    source_text = (case.raw_facts or "").strip()
    if not source_text:
        raise HTTPException(status_code=422, detail="案件尚无可纳入脱敏的原始事实文本")
    checksum = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    document = (
        db.query(models.Document)
        .filter(
            models.Document.case_id == case.id,
            models.Document.storage_provider == "case_raw_facts",
        )
        .order_by(models.Document.id.desc())
        .first()
    )
    changed = document is None or document.raw_text != source_text
    if not changed:
        return document

    if document is None:
        document = models.Document(
            case_id=case.id,
            filename="案件原始事实.txt",
            original_filename="案件原始事实.txt",
            file_type="txt",
            mime_type="text/plain",
            storage_provider="case_raw_facts",
            raw_text=source_text,
            file_size=len(source_text.encode("utf-8")),
            checksum=checksum,
            processing_status="ready",
            parsed_json=to_json({"file_name": "案件原始事实.txt", "source": "case_raw_facts"}),
            updated_at=utc_now(),
        )
        db.add(document)
    else:
        document.raw_text = source_text
        document.file_size = len(source_text.encode("utf-8"))
        document.checksum = checksum
        document.processing_status = "ready"
        document.extraction_error = ""
        document.updated_at = utc_now()
        for record in document.redactions:
            if record.status != "superseded":
                record.status = "superseded"
                record.updated_at = utc_now()
    try:
        db.flush()
        advance_material_version(
            db,
            case.id,
            reason="将案件原始事实纳入脱敏材料",
            source="case_raw_facts_materialized",
        )
        create_redaction_record(db, case, document, force=changed and bool(document.redactions))
        record_human_trace(
            db,
            case_id=case.id,
            action="纳入脱敏材料",
            object_type="案件原始事实",
            object_id=document.id,
            ai_suggestion="无 AI 原始建议",
            human_revision="已将案件原始事实作为独立材料副本纳入脱敏复核",
            reason="原始事实不会被脱敏副本覆盖",
            tags=["脱敏", "原始事实"],
        )
        db.add(
            models.WorkflowEvent(
                case_id=case.id,
                event_type="case_facts_materialized_for_redaction",
                message="案件原始事实已纳入脱敏材料",
                payload_json=to_json({"document_id": document.id}),
            )
        )
        db.commit()
        db.refresh(document)
    except Exception:
        db.rollback()
        raise
    return document
