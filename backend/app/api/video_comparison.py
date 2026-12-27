from __future__ import annotations

import json
import threading
from io import BytesIO
from typing import Literal
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from .. import models
from ..database import get_db
from ..services import video_comparison as service
from ..services.decision_traces import record_human_trace
from ..services.evidence_cards import cards_for, edition
from ..services.forensic_runs import canonical, root_dir
from ..services.lookup import require_case
from ..services.versioning import advance_material_version
from ..utils import to_json
from .ai_legal_workbench import guarded
from .local_vision import require_local

router = APIRouter(
    prefix="/vision/comparisons", tags=["video-comparison"], dependencies=[Depends(require_local)]
)
_archive_lock = threading.Lock()


@router.get("/runs")
def history():
    rows = []
    for path in (root_dir().parent / "comparisons").glob("*/result.json"):
        try:
            result = service.read_result(path.parent.name)
            rows.append(
                {key: result[key] for key in ["id", "state", "created_at", "source", "suspects"]}
            )
        except Exception:
            continue
    return sorted(rows, key=lambda row: row["created_at"], reverse=True)[:50]


@router.post("/runs")
async def create_run(
    background_tasks: BackgroundTasks,
    source: UploadFile = File(...),
    suspects: list[UploadFile] = File(...),
    samples: int = Form(96),
    include_ai: bool = Form(False),
):
    async def read(file):
        data = bytearray()
        while chunk := await file.read(1024 * 1024):
            if len(data) + len(chunk) > 200 * 1024 * 1024:
                raise HTTPException(413, "单份视频不能超过200 MB")
            data.extend(chunk)
        return file.filename or "video", bytes(data)

    try:
        if not 1 <= len(suspects) <= 4:
            raise HTTPException(422, "待比对视频须为1至4份")
        source_data = await read(source)
        targets = [await read(file) for file in suspects]
        result = await run_in_threadpool(
            guarded, service.start, source_data, targets, samples, include_ai
        )
        background_tasks.add_task(service.finish, result["id"])
        return JSONResponse(result, status_code=202)
    finally:
        for file in [source, *suspects]:
            await file.close()


@router.get("/runs/{run_id}")
def get_run(run_id: str):
    return guarded(service.read_result, run_id)


@router.get("/runs/{run_id}/explanation")
def explain_run(run_id: str):
    result = guarded(service.read_result, run_id, True)
    if result["state"] != "complete":
        raise HTTPException(409, "检测未完成，不能生成解释")
    return edition(cards_for(result))


@router.get("/runs/{run_id}/original")
def original(run_id: str, index: int = -1):
    result = guarded(service.read_result, run_id, True)
    if index < -1 or index >= len(result["suspects"]):
        raise HTTPException(422, "原件序号无效")
    asset = result["source"] if index == -1 else result["suspects"][index]
    return FileResponse(
        service.directory(run_id) / asset["stored_file"],
        filename=asset["filename"],
        media_type="application/octet-stream",
    )


@router.get("/runs/{run_id}/download")
def download(run_id: str, format: Literal["json", "zip"] = "json"):
    result = guarded(service.read_result, run_id, True)
    if result["state"] != "complete":
        raise HTTPException(409, "比对尚未完成")
    if format == "json":
        return Response(
            canonical(result),
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="LexFlow-Comparison-{run_id}.json"'
            },
        )
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as bundle:
        bundle.writestr("result.json", canonical(result))
        for asset in [result["source"], *result["suspects"]]:
            bundle.write(
                service.directory(run_id) / asset["stored_file"],
                "originals/" + asset["stored_file"],
            )
        bundle.writestr(
            "manifest.json",
            json.dumps(
                {
                    "run_id": run_id,
                    "result_sha256": result["result_sha256"],
                    "files": [result["source"], *result["suspects"]],
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
    return Response(
        buffer.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="LexFlow-Comparison-{run_id}.zip"'},
    )


class Archive(BaseModel):
    case_id: int = Field(gt=0)
    purpose: str = Field(default="视频表达重合与变形线索", min_length=1, max_length=100)


@router.post("/runs/{run_id}/archive", status_code=201)
def archive(run_id: str, body: Archive, db: Session = Depends(get_db)):
    with _archive_lock:
        result = guarded(service.read_result, run_id, True)
        if result["state"] != "complete":
            raise HTTPException(409, "未完成的比对记录不能归档")
        require_case(db, body.case_id)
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
            return {"id": existing.id, "case_id": body.case_id, "run_id": run_id}
        artifact = models.EvidenceArtifact(
            case_id=body.case_id,
            artifact_type="detection",
            title="视频二创比对 · " + result["source"]["filename"],
            source_type="upload",
            original_filename=result["source"]["filename"],
            source_sha256=result["source"]["sha256"],
            derived_sha256=result["result_sha256"],
            size=sum(item["bytes"] for item in [result["source"], *result["suspects"]]),
            duration=result["source"]["duration"],
            storage_policy="local_case_store",
            status="pending_review",
            engine=result["method"],
            created_by="video-comparison",
            payload=to_json(
                {
                    "schema_version": "lexflow.video-comparison.v1",
                    "evidence_cards": cards_for(result),
                    "operation_id": run_id,
                    "run_id": run_id,
                    "execution": result["execution"],
                    "purpose": body.purpose,
                    "original_retained": True,
                    "result_sha256": result["result_sha256"],
                    "source": result["source"],
                    "suspects": result["suspects"],
                    "comparisons": [
                        {
                            key: value
                            for key, value in item.items()
                            if key not in {"pairs", "ai_analysis"}
                        }
                        for item in result["comparisons"]
                    ],
                }
            ),
        )
        db.add(artifact)
        db.flush()
        advance_material_version(
            db, body.case_id, reason="归档视频二创比对记录", source="video_comparison"
        )
        record_human_trace(
            db,
            case_id=body.case_id,
            action="归档视频比对记录",
            object_type="证据",
            object_id=artifact.id,
            ai_suggestion=result["method"],
            human_revision=body.purpose,
            reason="承办人选定案件后归档真实比对记录",
        )
        db.commit()
        return {"id": artifact.id, "case_id": body.case_id, "run_id": run_id}
