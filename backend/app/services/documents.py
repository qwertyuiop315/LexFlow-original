"""案件材料：列出、取回与删除；原件最后才删，没删成的可以再试。"""

from __future__ import annotations

import logging
from typing import BinaryIO

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..utils import from_json, log_event
from .decision_traces import record_human_trace
from .material_scope import is_derived_document
from .storage import StorageError, StorageService, get_storage_service
from .versioning import advance_material_version

logger = logging.getLogger(__name__)


def list_documents(db: Session, case_id: int) -> list[models.Document]:
    return db.query(models.Document).filter(models.Document.case_id == case_id).all()


def document_storage(document: models.Document) -> StorageService:
    if (
        document.storage_provider in {"legacy_local", "inline_text", "case_raw_facts"}
        or not document.storage_key
    ):
        raise HTTPException(status_code=410, detail="旧材料或现场输入未保留可下载的原始文件")
    try:
        return get_storage_service(document.storage_provider)
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="材料存储服务暂时不可用") from exc


def presigned_download_url(document: models.Document, *, expires_in: int) -> str | None:
    """对象存储返回短期直连地址；本地存储没有这种地址，返回 None，由接口层改走下载接口。"""
    storage = document_storage(document)
    try:
        if not storage.exists(document.storage_key):
            raise HTTPException(status_code=410, detail="原始文件已不可用")
        return storage.create_presigned_download_url(document.storage_key, expires_in=expires_in)
    except StorageError as exc:
        raise HTTPException(status_code=503, detail="暂时无法生成下载地址") from exc


def open_original(document: models.Document) -> BinaryIO:
    """返回打开着的文件流，由调用方负责关闭。"""
    storage = document_storage(document)
    if document.storage_provider not in {"local", "vercel_blob", "blob"}:
        raise HTTPException(status_code=400, detail="对象存储文件请先获取短期下载地址")
    try:
        return storage.open_stream(document.storage_key)
    except StorageError as exc:
        raise HTTPException(status_code=410, detail="原始文件已不可用") from exc


def delete_document(
    db: Session, case_id: int, document_id: int, *, operation_id: str | None = None
) -> None:
    document = (
        db.query(models.Document)
        .filter(
            models.Document.id == document_id,
            models.Document.case_id == case_id,
        )
        .first()
    )
    if not document:
        raise HTTPException(status_code=404, detail="未找到材料")
    filename = document.original_filename or document.filename
    derived = is_derived_document(document)
    details = {"filename": filename}
    if document.storage_key and document.storage_provider not in {"legacy_local", "inline_text"}:
        details["storage_provider"] = document.storage_provider
        details["storage_key"] = document.storage_key
    try:
        record_human_trace(
            db,
            case_id=case_id,
            action="删除材料",
            object_type="材料",
            object_id=document.id,
            ai_suggestion="无 AI 原始建议",
            human_revision=filename,
            reason="人工删除案件材料及其原始文件",
            tags=["材料", "删除"],
        )
        db.delete(document)
        db.flush()
        if not derived:
            advance_material_version(
                db,
                case_id,
                reason="删除案件材料",
                source="document_delete",
                operation_id=operation_id,
            )
        log_event(db, case_id, "document_deleted", f"已删除材料：{filename}", details)
        db.commit()
    except Exception:
        db.rollback()
        raise
    delete_leftover_originals(db, case_id)


def delete_leftover_originals(db: Session, case_id: int) -> bool:
    """删掉本案已删除材料的原件，返回是否全部删完。

    原件不在数据库的事务里，所以等材料的删除提交以后才动它；没删成的留在事件里，
    下次在本案删除材料，或永久删除案件时再试。
    """
    leftovers: dict[tuple[str, str], dict] = {}
    events = (
        db.query(models.WorkflowEvent)
        .filter(
            models.WorkflowEvent.case_id == case_id,
            models.WorkflowEvent.event_type.in_(["document_deleted", "document_file_deleted"]),
        )
        .order_by(models.WorkflowEvent.id)
    )
    for event in events:
        details = from_json(event.payload_json, {})
        if "storage_key" not in details:
            continue
        original = (details["storage_provider"], details["storage_key"])
        if event.event_type == "document_deleted":
            leftovers[original] = details
        else:
            leftovers.pop(original, None)

    # 数据库可能重用材料编号，再传同一份文件会回到同一个位置，那是新材料的原件。
    for provider, key in db.query(
        models.Document.storage_provider, models.Document.storage_key
    ).filter(models.Document.case_id == case_id):
        leftovers.pop((provider, key), None)

    all_deleted = True
    for (provider, key), details in leftovers.items():
        try:
            get_storage_service(provider).delete(key)
        except StorageError:
            logger.warning("Original file could not be deleted case_id=%s", case_id, exc_info=True)
            all_deleted = False
            event_type = "document_file_delete_failed"
            message = "原始文件暂时没能删掉，下次在本案删除材料时会再试"
        else:
            event_type = "document_file_deleted"
            message = "原始文件已删除"
        log_event(db, case_id, event_type, f"{message}：{details['filename']}", details)
    db.commit()
    return all_deleted
