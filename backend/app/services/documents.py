"""案件材料：列出、取回与删除原件；删除失败时恢复原件，避免记录与文件对不上。"""

from __future__ import annotations

from pathlib import Path
from typing import BinaryIO

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .. import models
from ..utils import log_event
from .decision_traces import record_human_trace
from .material_scope import is_derived_document
from .storage import StorageError, StorageService, get_storage_service
from .versioning import advance_material_version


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
    storage = None
    backup_path: Path | None = None
    if document.storage_key and document.storage_provider not in {"legacy_local", "inline_text"}:
        storage = document_storage(document)
        try:
            backup_path = storage.download_to_temp(
                document.storage_key,
                suffix=f".{document.file_type}",
            )
            storage.delete(document.storage_key)
        except StorageError as exc:
            if backup_path:
                try:
                    with backup_path.open("rb") as source:
                        storage.put(document.storage_key, source, document.mime_type)
                except StorageError:
                    pass
                backup_path.unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail="原始文件删除失败，材料记录未删除") from exc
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
    try:
        db.flush()
        if not derived:
            advance_material_version(
                db,
                case_id,
                reason="删除案件材料",
                source="document_delete",
                operation_id=operation_id,
            )
        log_event(db, case_id, "document_deleted", f"已删除材料：{filename}")
        db.commit()
    except Exception:
        db.rollback()
        if storage and backup_path and document.storage_key:
            try:
                with backup_path.open("rb") as source:
                    storage.put(document.storage_key, source, document.mime_type)
            except StorageError:
                pass
        raise
    finally:
        if backup_path:
            backup_path.unlink(missing_ok=True)
