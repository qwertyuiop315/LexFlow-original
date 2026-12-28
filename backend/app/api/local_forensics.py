from __future__ import annotations

import threading
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import models
from ..database import get_db
from ..services import forensic_runs as runs
from ..services.evidence_cards import cards_for, edition
from ..services.local_vision import VisionError
from ..utils import to_json
from .local_vision import require_local

router = APIRouter(
    prefix="/vision/forensics", tags=["local-forensics"], dependencies=[Depends(require_local)]
)
_archive_lock = threading.Lock()


def guarded(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/audio/status")
def audio_status():
    from ..services.local_audio import audio_detector

    return audio_detector().status()


@router.get("/runs")
def list_runs(kind: Literal["audio", "image", "video"] | None = None):
    return runs.list_runs(kind)


@router.post("/runs", status_code=201)
async def create_run(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    kind: Literal["audio", "image", "video"] = Form(...),
    engine: Literal["general", "face", "community", "verify"] = Form("general"),
    frames: int = Form(6, ge=6, le=24),
    background: bool = Form(False),
    handoff: str | None = Form(None, pattern=r"^[A-Za-z0-9_-]{16,64}$"),
):
    if frames not in {6, 12, 24}:
        raise HTTPException(422, "采样帧数必须为 6、12 或 24。")
    limit = (50 if kind == "audio" else 20 if kind == "image" else 200) * 1024 * 1024
    data = bytearray()
    try:
        while chunk := await file.read(1024 * 1024):
            if len(data) + len(chunk) > limit:
                raise HTTPException(413, f"原件超过 {limit // 1024 // 1024} MB。")
            data.extend(chunk)
        if not data:
            raise HTTPException(422, "文件为空。")
        if background:
            result = await run_in_threadpool(
                guarded,
                runs.start_run,
                bytes(data),
                file.filename or "original",
                kind,
                handoff,
            )
            background_tasks.add_task(runs.finish_run, result["id"], engine, frames)
            return JSONResponse(result, status_code=202)
        return await run_in_threadpool(
            guarded,
            runs.create_run,
            bytes(data),
            file.filename or "original",
            kind,
            engine,
            frames,
            handoff,
        )
    finally:
        await file.close()


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    return guarded(runs.get_run, run_id)


@router.delete("/runs/{run_id}", status_code=204)
def delete_run(run_id: str, db: Session = Depends(get_db)):
    """Delete the original and its results together. A run archived to a case is evidence there."""
    with _archive_lock:
        result = guarded(runs.get_run, run_id)
        archived = db.query(models.EvidenceArtifact.id).filter(
            models.EvidenceArtifact.derived_sha256 == result["result_sha256"],
            models.EvidenceArtifact.deleted_at.is_(None),
        )
        if archived.first():
            raise HTTPException(409, "这条检测记录已经归档到案件，不能单独删除。")
        guarded(runs.delete_run, run_id)


@router.get("/runs/{run_id}/explanation")
def explain_run(run_id: str):
    result = guarded(runs.get_run, run_id, verify_original=True)
    if result["state"] != "complete":
        raise HTTPException(409, "检测未完成，不能生成解释")
    return edition(cards_for(result))


@router.get("/runs/{run_id}/original")
def original(run_id: str):
    result = guarded(runs.get_run, run_id, verify_original=True)
    return FileResponse(
        runs.run_dir(run_id) / "original.media",
        filename=result["filename"],
        media_type="application/octet-stream",
    )


@router.get("/runs/{run_id}/report")
def report(run_id: str, format: Literal["pdf", "html", "txt", "json", "zip"] = "html"):
    result = guarded(runs.get_run, run_id, verify_original=True)
    if format == "zip":
        return Response(
            guarded(runs.report_bundle, run_id),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="LexFlow-{run_id}.zip"'},
        )
    if format == "json":
        return Response(runs.canonical(result), media_type="application/json")
    if format == "pdf":
        from ..services.forensic_pdf import render_forensic_pdf

        return Response(
            render_forensic_pdf(result),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="LexFlow-{run_id}.pdf"'},
        )
    if format == "txt":
        return Response(runs.report_text(result), media_type="text/plain; charset=utf-8")
    return Response(runs.report_html(result), media_type="text/html; charset=utf-8")


class Review(BaseModel):
    reviewer: str = Field(min_length=1, max_length=100)
    decision: Literal["confirmed", "needs_more", "rejected"]
    note: str = Field(min_length=1, max_length=5000)

    @field_validator("reviewer", "note")
    @classmethod
    def not_blank(cls, value):
        if not value.strip():
            raise ValueError("复核人和意见不能为空。")
        return value.strip()


@router.post("/runs/{run_id}/reviews", status_code=201)
def review(run_id: str, body: Review):
    return guarded(
        runs.append_review, run_id, body.reviewer.strip(), body.decision, body.note.strip()
    )


class Archive(BaseModel):
    case_id: int = Field(gt=0)
    purpose: str = Field(min_length=1, max_length=100)


@router.post("/runs/{run_id}/archive", status_code=201)
def archive(run_id: str, body: Archive, db: Session = Depends(get_db)):
    # The local launcher uses one worker; serialize the lookup and insert so
    # simultaneous clicks cannot create duplicate evidence artifacts.
    with _archive_lock:
        return _archive(run_id, body, db)


def _archive(run_id: str, body: Archive, db: Session):
    result = guarded(runs.get_run, run_id, verify_original=True)
    if result["state"] != "complete":
        raise HTTPException(409, "未完成的检测记录不能归档为检测证据。")
    case = (
        db.query(models.Case)
        .filter(models.Case.id == body.case_id, models.Case.deleted_at.is_(None))
        .first()
    )
    if not case:
        raise HTTPException(404, "案件不存在或已删除。")
    existing = (
        db.query(models.EvidenceArtifact)
        .filter(
            models.EvidenceArtifact.case_id == body.case_id,
            models.EvidenceArtifact.derived_sha256 == result["result_sha256"],
            models.EvidenceArtifact.deleted_at.is_(None),
        )
        .first()
    )
    if existing:
        return {"id": existing.id, "status": existing.status, "run_id": run_id}
    runs.keep_run(run_id)
    payload = {
        "schema_version": "lexflow.forensics.archive.v1",
        "evidence_cards": cards_for(result),
        "operation_id": run_id,
        "run_id": run_id,
        "result_sha256": result["result_sha256"],
        "summary": result["summary"],
        "purpose": body.purpose,
        "execution": result["execution"],
        "original_retained": True,
        "model": result["model"],
    }
    artifact = models.EvidenceArtifact(
        case_id=body.case_id,
        artifact_type="detection",
        title=f"内容检测 · {result['filename']}",
        source_type="upload",
        original_filename=result["filename"],
        source_sha256=result["source_sha256"],
        derived_sha256=result["result_sha256"],
        size=result["size"],
        duration=result.get("duration"),
        storage_policy="local_case_store",
        status="pending_review",
        model_hash=result["model"]["sha256"],
        engine=result["model"]["name"],
        payload=to_json(payload),
        created_by="local-forensics",
    )
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return {"id": artifact.id, "status": artifact.status, "run_id": run_id}
