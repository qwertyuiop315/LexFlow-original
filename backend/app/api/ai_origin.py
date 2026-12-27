"""Local-only adapter. Never forward browser credentials to a detector."""

import hashlib
import hmac
import os
from typing import Literal
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict
from starlette.concurrency import run_in_threadpool

from ..database import get_db
from ..models import Case
from ..services import origin_archive as archive
from . import origin_records, origin_report
from .local_vision import require_local


def scope(request: Request, case_id: int | None = Query(None, gt=0), db=Depends(get_db)):
    request.state.case_id = case_id
    request.state.origin_scope = "standalone"
    if case_id is not None:
        case = db.query(Case).filter(Case.id == case_id, Case.deleted_at.is_(None)).first()
        if not case:
            raise HTTPException(404, "案件不存在或已删除")
        request.state.origin_scope = f"case/{case.id}/{case.created_at}"


router = APIRouter(prefix="/v1/ai-origin", tags=["ai-origin"], dependencies=[Depends(scope)])


def local_access(request):
    allowed = os.getenv(
        "CORS_ORIGINS",
        "http://127.0.0.1:8784,http://localhost:8784,http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1", "testclient"}
        or request.headers.get("origin") not in {None, *[s.strip() for s in allowed]}
    ):
        raise HTTPException(403, "仅允许本机工作台使用")


async def bridge(request, path, **kwargs):
    local_access(request)
    key = os.getenv("LEXFLOW_ORIGIN_KEY")
    if not key:
        raise HTTPException(503, "本地来源分析服务未启用")
    workspace = os.getenv("LEXFLOW_ACCESS_TOKEN", "").strip() or "local-workbench"
    headers = {
        "X-Origin-Key": key,
        "X-Origin-Owner": hashlib.sha256(
            ("origin:" + workspace + ":" + request.state.origin_scope).encode()
        ).hexdigest(),
    }
    try:
        async with httpx.AsyncClient(
            base_url="http://127.0.0.1:8791", trust_env=False, timeout=12
        ) as client:
            nonce = uuid4()
            proof = await client.get("/challenge", params={"nonce": str(nonce)})
            proof.raise_for_status()
            if proof.json() != hmac.digest(key.encode(), nonce.bytes, "sha256").hex():
                raise HTTPException(503, "本地服务身份校验失败")
            response = await client.request(request.method, path, headers=headers, **kwargs)
            if response.status_code in (404, 409, 413, 422, 429, 503):
                raise HTTPException(response.status_code, response.json()["detail"])
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(503, "来源分析服务暂不可用") from exc


@router.get("/capabilities")
async def capabilities(request: Request):
    try:
        return await bridge(request, "/capabilities")
    except HTTPException as exc:
        if exc.status_code != 503:
            raise
        return {"available": False, "reason": exc.detail}


@router.post("/materials")
async def materials(request: Request, document: bool = False):
    async def chunks():
        size = 0
        async for chunk in request.stream():
            size += len(chunk)
            if document and size > 524288:
                raise HTTPException(413, "文件超过 512 KiB")
            if size > 200 * 1024 * 1024:
                raise HTTPException(413, "媒体文件超过 200 MiB")
            yield chunk

    return await bridge(
        request, "/materials?document=1" if document else "/materials", content=chunks()
    )


class Preview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    material_id: UUID
    filename: str
    provider: Literal["private", "sapling"]
    first: int
    last: int


class Start(BaseModel):
    approved_preview: UUID | None = None
    model_config = ConfigDict(extra="forbid")
    material_id: UUID | None = None
    record_id: UUID | None = None
    operation_id: UUID
    filename: str | None = None


@router.post("/runs")
async def start(request: Request, body: Start, db=Depends(get_db)):
    if body.approved_preview and not body.material_id:
        raise HTTPException(422, "仅支持中文文本片段")
    if bool(body.record_id) == bool(body.material_id):
        raise HTTPException(422, "请选择一份材料或一条检测记录")
    if body.material_id:
        return await bridge(request, "/runs", json=body.model_dump(mode="json", exclude_none=True))
    require_local(request)
    run, path = await run_in_threadpool(
        origin_records.read_record, db, request.state.case_id, body.record_id
    )
    try:
        record = origin_records.project(run)
    except (KeyError, ValueError, TypeError) as exc:
        raise HTTPException(409, "检测记录字段不完整") from exc

    async def chunks():
        with path.open("rb") as f:
            while data := await run_in_threadpool(f.read, 1024**2):
                yield data

    if not path.is_file():
        raise HTTPException(409, "找不到检测原件")
    if path.stat().st_size > 200 * 1024**2:
        raise HTTPException(413, "原件超过 200 MiB")
    material = await bridge(request, "/materials", content=chunks())
    if material["sha"] != record["source_sha256"]:
        raise HTTPException(409, "原件摘要与记录不一致")
    return await bridge(
        request,
        "/runs",
        json={
            "operation_id": str(body.operation_id),
            "material_id": material["id"],
            "record": record,
        },
    )


@router.get("/records", dependencies=[Depends(require_local)])
def records(request: Request, db=Depends(get_db)):
    return origin_records.records(db, request.state.case_id)


@router.get("/runs/{id}")
async def status(request: Request, id: UUID):
    return await bridge(request, f"/runs/{id}")


@router.delete("/runs/{id}")
async def forget(request: Request, id: UUID):
    """Results already read: the original does not have to stay for the daily cleanup."""
    return await bridge(request, f"/runs/{id}")


async def checked(request, id, db):
    report = await bridge(request, f"/runs/{id}/results")
    path = None
    if link := report.get("record"):
        require_local(request)
        run, path = await run_in_threadpool(
            origin_records.read_record, db, request.state.case_id, link["id"]
        )
        if (
            run["result_sha256"] != link["result_sha256"]
            or run["source_sha256"] != report["source_sha256"]
        ):
            raise HTTPException(409, "引用记录已改变，请重新核验")
    return report, path


@router.get("/runs/{id}/results")
async def results(request: Request, id: UUID, db=Depends(get_db)):
    report, _ = await checked(request, id, db)
    return report


@router.get("/runs/{id}/report")
async def export(request: Request, id: UUID, db=Depends(get_db)):
    report, _ = await checked(request, id, db)
    return Response(
        origin_report.render(report),
        media_type="text/html",
        headers={
            "Content-Disposition": f'attachment; filename="origin-{id}.html"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/runs/{id}/original")
async def playback(request: Request, id: UUID, db=Depends(get_db)):
    report, path = await checked(request, id, db)
    if not path or not path.is_file():
        raise HTTPException(404, "未找到引用原件")

    def verified():
        if path.stat().st_size != report["size"]:
            raise HTTPException(409, "原件大小异常")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != report["source_sha256"]:
            raise HTTPException(409, "原件摘要校验失败")
        return data

    mime = {
        "jpg": "image/jpeg",
        "webp": "image/webp",
        "png": "image/png",
        "mp4": "video/mp4",
        "webm": "video/webm",
        "mp3": "audio/mpeg",
        "wav": "audio/wav",
    }[report["format"]]
    return Response(
        await run_in_threadpool(verified),
        media_type=mime,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "attachment",
        },
    )


@router.post("/runs/{id}/cancel")
async def cancel(request: Request, id: UUID):
    return await bridge(request, f"/runs/{id}/cancel")


@router.get("/providers")
async def providers(request: Request):
    return await bridge(request, "/providers")


@router.post("/previews")
async def preview(request: Request, body: Preview):
    return await bridge(request, "/previews", json=body.model_dump(mode="json"))


@router.get("/previews/{id}")
async def consent(request: Request, id: UUID):
    return await bridge(request, f"/previews/{id}")


@router.post("/previews/{id}/revoke")
async def withdraw(request: Request, id: UUID):
    return await bridge(request, f"/previews/{id}/revoke")


@router.get("/runs/{id}/combined")
async def combined(request: Request, id: UUID):
    return await bridge(request, f"/runs/{id}/combined")


@router.get("/runs/{id}/combined-report")
async def combined_report(request: Request, id: UUID):
    report = await combined(request, id)
    return Response(
        origin_report.render(report),
        media_type="text/html",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="origin-{id}-v2.html"',
        },
    )


def archive_scope(request: Request):
    local_access(request)
    if not archive.enabled():
        raise HTTPException(503, "来源复核已关闭")
    if not request.state.case_id:
        raise HTTPException(422, "请先选择案件再核验")
    return request.state.case_id


def load_archive(id: int, case_id=Depends(archive_scope), db=Depends(get_db)):
    a = archive.query(db, case_id).filter_by(id=id).first()
    if not a or a.status in ("superseded", "invalid"):
        raise HTTPException(404, "该案件没有此有效记录")
    return a


@router.post("/runs/{id}/archive")
async def store(
    request: Request,
    id: UUID,
    body: archive.Archive,
    case_id=Depends(archive_scope),
    db=Depends(get_db),
):
    r = await bridge(request, f"/runs/{id}/verify/{body.revision}")
    if (
        r["run_id"] != str(id)
        or r.get("revision", 1) != body.revision
        or r["result_sha256"] != body.result_sha256
    ):
        raise HTTPException(409, "版本或报告摘要不一致")
    if link := r.get("record"):
        require_local(request)
        run, path = await run_in_threadpool(origin_records.read_record, db, case_id, link["id"])
        if (
            run["result_sha256"] != link["result_sha256"]
            or run["source_sha256"] != r["source_sha256"]
            or not path.is_file()
            or await run_in_threadpool(file_sha, path) != r["source_sha256"]
        ):
            raise HTTPException(409, "原检测或原件发生变化")
    try:
        return {"id": archive.archive(db, case_id, r)}
    except (ValueError, KeyError, TypeError) as exc:
        db.rollback()
        raise HTTPException(409, "报告无法通过归档校验") from exc


def file_sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


@router.get("/archives")
def list_archives(case_id=Depends(archive_scope), db=Depends(get_db)):
    return [
        {"id": a.id, "title": a.title, "status": a.status}
        for a in archive.query(db, case_id).order_by(archive.EvidenceArtifact.id.desc()).all()
        if a.status not in ("invalid", "superseded")
    ]


@router.get("/archives/{id}")
def archive_detail(a=Depends(load_archive)):
    return archive.detail(a)


@router.get("/archives/{id}/report")
def archive_report(a=Depends(load_archive)):
    p, _ = archive.verified(a)
    return Response(
        origin_report.render(p["origin_report"]),
        media_type="text/html",
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="origin-case-{a.id}.html"',
        },
    )


@router.post("/archives/{id}/reviews")
def submit_review(body: archive.Review, a=Depends(load_archive), db=Depends(get_db)):
    return archive.review(db, a, body)
