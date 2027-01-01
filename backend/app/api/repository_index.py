"""Local, case-authorized repository index. No host paths accepted from clients."""

import json
import logging
import sqlite3
import tempfile
import threading
from contextlib import contextmanager
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from ..database import get_db
from ..services.repository_index import catalog, evolution, history_evidence, ingest, matches, store
from .software_comparison import check_case, require_local, snapshot

router = APIRouter(
    prefix="/software-comparisons/cases/{case_id}/indexes",
    tags=["repository-index"],
    dependencies=[Depends(require_local)],
)
_logger = logging.getLogger(__name__)
_worker = threading.BoundedSemaphore(1)
_model = threading.BoundedSemaphore(1)


class Create(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    consent: Literal[True]


class Batch(BaseModel):
    side: Literal["A", "B", "U"]
    batch: str = Field(min_length=1, max_length=120)


@contextmanager
def errors():
    try:
        yield
    except FileNotFoundError as exc:
        raise HTTPException(404, "索引、查询或候选不存在，可能已被替换") from exc
    except store.Busy as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except (sqlite3.Error, OSError) as exc:
        raise HTTPException(
            503, "本机索引暂不可用，请检查目录路径长度、写入权限、磁盘空间和文件占用"
        ) from exc


def index(case_id: int, index_id: str, db: Session = Depends(get_db)):
    check_case(db, case_id)
    with errors():
        idx = store.Repository(catalog.root(db), case_id, index_id)
        if not idx.path.is_file():
            raise FileNotFoundError
        return idx


@router.get("")
def listing(case_id: int, db: Session = Depends(get_db)):
    check_case(db, case_id)
    with errors():
        return [idx.summary() for idx in catalog.indexes(db, case_id)]


@router.post("")
def create(case_id: int, body: Create, db: Session = Depends(get_db)):
    check_case(db, case_id)
    with errors():
        idx = store.Repository(catalog.root(db), case_id, uuid4().hex)
        idx.create(body.name)
        return idx.summary()


@router.get("/{index_id}")
def status(idx=Depends(index)):
    with errors():
        return idx.summary()


@router.delete("/{index_id}")
def delete(case_id: int, idx=Depends(index), db: Session = Depends(get_db)):
    with errors():
        history_evidence.invalidate(db, case_id, idx)
        matches.invalidate(db, case_id, idx)
        idx.delete()
        return {"deleted": True}


@router.post("/{index_id}/stage")
def stage(
    case_id: int,
    db: Session = Depends(get_db),
    side: Literal["A", "B", "U"] = Form(...),
    batch: str = Form(..., max_length=120),
    archive: UploadFile | None = File(None),
    github: str | None = Form(None, max_length=400),
    paths: str | None = Form(None, max_length=300000),
    files: list[UploadFile] | None = File(None),
    group: str | None = Form(None, max_length=100),
    upload_id: str | None = Form(None, pattern="^[0-9a-f]{32}$"),
    part: int = Form(1, ge=1, le=1024),
    parts: int = Form(1, ge=1, le=1024),
    skipped_reasons: str | None = Form(None, max_length=300),
    skipped: int = Form(0, ge=0, le=10000000),
    idx=Depends(index),
):
    with errors():
        if sum(map(bool, (archive, github, files))) != 1:
            raise ValueError("每次请选择一种输入")
        if archive:
            material, origin = ingest.archive(snapshot(archive)[1])
        elif github:
            material, origin = ingest.github(github)
        else:
            try:
                labels = json.loads(paths or "null")
            except (ValueError, RecursionError) as exc:
                raise ValueError("文件路径清单格式有误") from exc
            if not isinstance(labels, list) or len(files) > ingest.MAX_DIRECTORY:
                raise ValueError("请检查目录路径并分批提交，单批不超过 256 个文件")
            payload = []
            remaining = ingest.MAX_UPLOAD
            for upload in files:
                data = upload.file.read(remaining + 1)
                remaining -= len(data)
                if remaining < 0:
                    raise HTTPException(413, "每批目录上传不能超过 8 MiB")
                payload.append(data)
            material, origin = ingest.directory(labels, payload)
            if group is not None:
                group = group.strip()
                if not group or part > parts or batch.strip() != store.label(group, part, parts):
                    raise ValueError("目录分片名或顺序有误")
                origin.update(group=group, part=part, parts=parts)
                if upload_id:
                    origin["upload_id"] = upload_id
            origin["ignored"] += skipped
            if skipped_reasons:
                reasons = json.loads(skipped_reasons)
                if (
                    not isinstance(reasons, dict)
                    or set(reasons) - {"client_size", "client_extension", "client_directory"}
                    or any(type(n) is not int or n < 0 for n in reasons.values())
                    or sum(reasons.values()) != skipped
                ):
                    raise ValueError("跳过数量与明细不一致")
                origin["ignored_by_reason"].update(reasons)
            else:
                origin["ignored_by_reason"]["client"] = skipped
        idx.stage(side, batch, material, origin, existing=True)
        history_evidence.invalidate(db, case_id, idx)
        matches.invalidate(db, case_id, idx)
        return idx.summary()


@router.post("/{index_id}/remove")
def remove(body: Batch, case_id: int, idx=Depends(index), db: Session = Depends(get_db)):
    with errors():
        idx.stage(body.side, body.batch, {}, existing=True)
        history_evidence.invalidate(db, case_id, idx)
        matches.invalidate(db, case_id, idx)
        return idx.summary()


@router.post("/{index_id}/run")
def run(idx=Depends(index)):
    if not _worker.acquire(blocking=False):
        raise HTTPException(429, "已有全仓检索任务运行中")
    started = threading.Event()
    failures = []

    def background():
        try:
            idx.run(started.set)
        except Exception as exc:
            if not started.is_set():
                failures.append(exc)
            else:
                _logger.error("Repository indexing failed (%s)", type(exc).__name__)
        finally:
            _worker.release()
            started.set()

    try:
        threading.Thread(target=background, daemon=True, name="repository-index").start()
    except RuntimeError:
        _worker.release()
        raise
    with errors():
        started.wait()
        if failures:
            raise failures[0]
        return idx.summary()


@router.post("/{index_id}/pause")
def pause(idx=Depends(index)):
    with errors():
        idx.request("paused")
        return idx.summary()


@router.post("/{index_id}/cancel")
def cancel(idx=Depends(index)):
    with errors():
        idx.request("cancelled")
        return idx.summary()


@router.get("/{index_id}/coverage")
def coverage(
    offset: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    q: str = Query("", max_length=120),
    reason: str = Query("all", max_length=50),
    idx=Depends(index),
):
    with errors():
        return idx.coverage(offset=offset, limit=limit, q=q, reason=reason)


@router.get("/{index_id}/results")
def results(
    offset: int = Query(0, ge=0, le=store.MAX_FUNCTIONS),
    limit: int = Query(10, ge=1, le=100),
    q: str = Query("", max_length=120),
    status: Literal["all", "verified", "empty", "pending"] = "all",
    idx=Depends(index),
):
    with errors():
        return idx.page(offset, limit, q, status)


@router.get("/{index_id}/preview/{row_id}/{position}")
def preview(row_id: int, position: int, idx=Depends(index)):
    with errors():
        data = idx.preview(row_id, position)
        summary = idx.summary()
        return data | {"stats": summary["stats"], "revision": summary["revision"]}


@router.post("/{index_id}/rerank/{row_id}")
def rerank(row_id: int, idx=Depends(index)):
    if not _model.acquire(blocking=False):
        raise HTTPException(429, "本地代码模型正在处理另一组候选")
    try:
        with errors():
            return idx.rerank(row_id)
    finally:
        _model.release()


@router.get("/{index_id}/report")
def report(idx=Depends(index), automatic: bool = False):
    with errors():
        stream = tempfile.TemporaryFile(mode="w+", encoding="utf-8")  # noqa: SIM115 - closed after streaming
        try:
            idx.report(stream, automatic=automatic)
            suffix = "-automatic" if automatic else ""
            stream.seek(0)
            return StreamingResponse(
                iter(lambda: stream.read(65536), ""),
                media_type="application/json",
                headers={
                    "Content-Disposition": f'attachment; filename="index-{idx.id}{suffix}.json"'
                },
                background=BackgroundTask(stream.close),
            )
        except Exception:
            stream.close()
            raise


def _private_history(response: Response):
    response.headers["Cache-Control"] = "no-store"


_history = APIRouter(prefix="/{index_id}/evolution", dependencies=[Depends(_private_history)])
_slot = threading.BoundedSemaphore(1)


@contextmanager
def _trace_slot():
    if not _slot.acquire(blocking=False):
        raise HTTPException(429, "本机正在追踪另一组片段，请稍后重试")
    try:
        with errors():
            yield
    finally:
        _slot.release()


@_history.get("")
def history_catalog(idx=Depends(index)):
    with errors():
        return evolution.catalog(idx)


@_history.get("/files")
def history_files(
    version: evolution.Key,
    revision: int = Query(ge=0),
    q: str = Query("", max_length=240),
    offset: int = Query(0, ge=0, le=store.MAX_FILES),
    idx=Depends(index),
):
    with errors():
        return evolution.files(idx, revision, version, q.strip(), offset)


@_history.post("/preview")
def history_preview(body: evolution.Focus, idx=Depends(index)):
    with errors():
        return evolution.preview(idx, body)


@_history.post("/github/{version}")
def history_commit(
    case_id: int,
    version: evolution.Key,
    body: evolution.Request,
    idx=Depends(index),
    db: Session = Depends(get_db),
):
    with errors():
        info = evolution.github(idx, version, body.revision)
        history_evidence.invalidate(db, case_id, idx)
        return info


@_history.post("/trace")
def history_trace(body: evolution.Trace, idx=Depends(index)):
    with _trace_slot():
        return evolution.trace(idx, body)


@_history.post("/save/{sha}")
def history_save(sha: evolution.Digest, body: evolution.Trace, idx=Depends(index)):
    with _trace_slot():
        return evolution.save(idx, body, sha)


@_history.get("/saved/{sha}")
def history_saved(sha: evolution.Digest, idx=Depends(index)):
    with errors():
        return evolution.saved(idx, sha)


router.include_router(_history)
