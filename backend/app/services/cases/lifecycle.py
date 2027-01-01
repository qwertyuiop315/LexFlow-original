"""案件的列出、移入回收站、恢复与永久删除。"""

from __future__ import annotations

from pathlib import Path

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ... import models, schemas
from ...clock import utc_now
from ...utils import log_event
from ..case_overview import build_case_overviews
from ..documents import delete_leftover_originals, document_storage
from ..repository_index import catalog, store
from ..storage import StorageError, StorageService


def list_active_cases(db: Session) -> list[models.Case]:
    return (
        db.query(models.Case)
        .filter(models.Case.deleted_at.is_(None))
        .order_by(models.Case.created_at.desc())
        .all()
    )


def list_active_case_overviews(
    db: Session, *, limit: int, offset: int
) -> list[schemas.CaseOverviewOut]:
    cases = (
        db.query(models.Case)
        .filter(models.Case.deleted_at.is_(None))
        .order_by(models.Case.created_at.desc(), models.Case.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return build_case_overviews(db, cases)


def list_deleted_cases(db: Session) -> list[models.Case]:
    return (
        db.query(models.Case)
        .filter(models.Case.deleted_at.is_not(None))
        .order_by(models.Case.deleted_at.desc())
        .all()
    )


def archive_case(db: Session, case: models.Case) -> schemas.CaseLifecycleOut:
    """只移入回收站并记下原状态，恢复时能回到删除前的样子。"""
    case.deleted_from_status = case.status
    case.status = "deleted"
    case.deleted_at = utc_now()
    log_event(db, case.id, "case_archived", "案件已移入回收站")
    db.commit()
    return schemas.CaseLifecycleOut(case_id=case.id, status=case.status, deleted_at=case.deleted_at)


def restore_case(db: Session, case: models.Case) -> schemas.CaseLifecycleOut:
    if case.deleted_at is None:
        return schemas.CaseLifecycleOut(
            case_id=case.id, status=case.status, deleted_at=None, replayed=True
        )
    case.status = case.deleted_from_status or "created"
    case.deleted_from_status = None
    case.deleted_at = None
    log_event(db, case.id, "case_restored", "案件已从回收站恢复")
    db.commit()
    return schemas.CaseLifecycleOut(case_id=case.id, status=case.status, deleted_at=None)


def _put_back_originals(backups: list[tuple[StorageService, str, Path, str]]) -> None:
    """原件和数据库不在同一个事务里，删除失败时只能靠备份把已删的原件放回去。"""
    for storage, key, backup_path, mime_type in backups:
        try:
            with backup_path.open("rb") as source:
                storage.put(key, source, mime_type)
        except StorageError:
            pass


def permanently_delete_case(db: Session, case: models.Case, confirmation_title: str) -> None:
    if case.deleted_at is None:
        raise HTTPException(status_code=409, detail="案件必须先移入回收站，才能永久删除")
    if confirmation_title.strip() != case.title:
        raise HTTPException(status_code=422, detail="确认标题与案件标题不一致")
    try:
        with catalog.retiring(db, case.id):
            _delete_case_and_documents(db, case)
    except store.Busy as exc:
        raise HTTPException(
            status_code=409, detail="案件索引正在使用，请在任务停止后重试。"
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=503, detail="案件文件清理失败，请核对案件和索引状态。"
        ) from exc


def _delete_case_and_documents(db: Session, case: models.Case) -> None:
    # 没删成的原件只记在案件事件里，案件一删就再也找不到它们。
    if not delete_leftover_originals(db, case.id):
        raise HTTPException(
            status_code=503, detail="案件原始文件删除失败，案件未永久删除，请稍后再试"
        )

    documents = list(db.query(models.Document).filter(models.Document.case_id == case.id).all())
    backups: list[tuple[StorageService, str, Path, str]] = []
    try:
        seen_objects: set[tuple[str, str]] = set()
        for document in documents:
            if not document.storage_key or document.storage_provider in {
                "legacy_local",
                "inline_text",
                "case_raw_facts",
            }:
                continue
            identity = (document.storage_provider, document.storage_key)
            if identity in seen_objects:
                continue
            seen_objects.add(identity)
            storage = document_storage(document)
            backup_path = storage.download_to_temp(
                document.storage_key, suffix=f".{document.file_type}"
            )
            backups.append((storage, document.storage_key, backup_path, document.mime_type))
            storage.delete(document.storage_key)

        # Existing media may have an independent lifecycle. A selected source
        # file and its frozen repository evidence belong exclusively to this case.
        db.query(models.IssueEvidencePosition).filter_by(case_id=case.id).delete()
        for item in (
            db.query(models.EvidenceArtifact)
            .filter_by(case_id=case.id)
            .filter(
                models.EvidenceArtifact.engine.in_(("repository-match-v1", "repository-history-v1"))
            )
            .all()
        ):
            db.query(models.RepositoryMatchSource).filter_by(artifact_id=item.id).delete()
            db.query(models.RepositoryHistorySource).filter_by(artifact_id=item.id).delete()
            db.delete(item)
        db.flush()
        db.delete(case)
        db.flush()
        db.commit()
    except StorageError as exc:
        db.rollback()
        _put_back_originals(backups)
        raise HTTPException(status_code=503, detail="案件原始文件删除失败，案件未永久删除") from exc
    except Exception:
        db.rollback()
        _put_back_originals(backups)
        raise
    finally:
        for _, _, backup_path, _ in backups:
            backup_path.unlink(missing_ok=True)
