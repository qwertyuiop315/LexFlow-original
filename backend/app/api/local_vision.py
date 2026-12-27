from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from ..services.aigc_detector import detector
from ..services.local_vision import VisionError, enabled, local_vision


def require_local(request: Request):
    if not enabled():
        raise HTTPException(503, "本地视觉引擎未启用。")
    if not request.client or request.client.host not in {"127.0.0.1", "::1", "testclient"}:
        raise HTTPException(403, "视觉引擎仅接受本机请求。")
    origin = request.headers.get("origin")
    allowed = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(",")
    if origin and origin not in {item.strip() for item in allowed}:
        raise HTTPException(403, "不允许此来源访问本地视觉引擎。")


router = APIRouter(prefix="/vision", tags=["local-vision"], dependencies=[Depends(require_local)])
transcoding = threading.Lock()


@router.get("/status")
def status():
    return local_vision.status()


@router.post("/sessions")
def create_session(client_id: str | None = Query(default=None, pattern=r"^[a-zA-Z0-9-]{16,64}$")):
    try:
        return local_vision.new_session(client_id)
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.delete("/sessions/{session_id}", status_code=204)
@router.post("/sessions/{session_id}/close", status_code=204)
def close_session(session_id: str):
    local_vision.close_session(session_id)


async def bounded_body(request: Request, limit: int) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, "输入文件超过本地处理大小上限。")
        data.extend(chunk)
    if not data:
        raise HTTPException(422, "文件为空。")
    return bytes(data)


@router.get("/aigc/status")
def aigc_status():
    return detector().status()


@router.post("/aigc/prepare")
def aigc_prepare(engine: Literal["general", "face", "community"] = "general"):
    try:
        return detector().prepare(engine)
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/aigc/frame")
async def aigc_frame(request: Request, engine: Literal["general", "face", "community"] = "general"):
    data = await bounded_body(request, 2_000_000)
    try:
        return await run_in_threadpool(detector().score, engine, data)
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.get("/aigc/external/status")
def aigc_external_status(provider: Literal["illuminarty"] = "illuminarty"):
    try:
        from ..services.illuminarty_client import illuminarty_client
    except ModuleNotFoundError as exc:
        if exc.name != "app.services.illuminarty_client":
            raise
        return {
            "provider": provider,
            "configured": False,
            "mode": "unavailable",
            "endpoint": "",
            "message": "当前仓库未包含此外部引擎连接器，本地模型仍可正常使用。",
        }
    return illuminarty_client().check_availability()


@router.post("/aigc/external")
async def aigc_external(request: Request, provider: Literal["illuminarty"] = "illuminarty"):
    """Run AIGC detection through an external third-party engine."""
    try:
        from ..services.illuminarty_client import illuminarty_client
    except ModuleNotFoundError as exc:
        if exc.name != "app.services.illuminarty_client":
            raise
        raise HTTPException(503, "此外部引擎连接器未安装，请使用已内置的本地检测模型。") from exc
    content_type = (request.headers.get("content-type") or "").lower()
    client = illuminarty_client()

    if "application/json" in content_type:
        import json as _json

        body = await request.body()
        try:
            payload = _json.loads(body)
        except Exception:
            raise HTTPException(422, "JSON 解析失败。") from None
        url = payload.get("url")
        if not url or not isinstance(url, str):
            raise HTTPException(422, "请提供 url 字段。")
        try:
            return await client.analyze_url(url)
        except Exception as exc:
            raise HTTPException(502, f"外部引擎请求失败：{exc}") from exc
    else:
        data = await bounded_body(request, 20_000_000)
        try:
            return await client.analyze_image(data)
        except Exception as exc:
            raise HTTPException(502, f"外部引擎请求失败：{exc}") from exc


@router.post("/aigc/sample-video")
async def aigc_sample_video(request: Request, frames: int = Query(default=6, ge=1, le=24)):
    from ..services.aigc_sampling import sample_original

    if frames not in {6, 12, 24}:
        raise HTTPException(422, "采样帧数必须为 6、12 或 24。")
    data = await bounded_body(request, 200 * 1024 * 1024)
    try:
        return await run_in_threadpool(sample_original, data, frames)
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/sessions/{session_id}/frames")
async def frame(
    session_id: str,
    request: Request,
    timestamp: float = Query(ge=0, le=86_400, allow_inf_nan=False),
    sequence: int = Query(ge=0),
    mode: Literal["combined", "faces", "objects"] = "combined",
    confidence: float = Query(default=0.4, ge=0.1, le=0.95, allow_inf_nan=False),
    face_confidence: float = Query(default=0.75, ge=0.5, le=0.99, allow_inf_nan=False),
    nms: float = Query(default=0.4, ge=0.1, le=0.8, allow_inf_nan=False),
):
    data = await bounded_body(request, 1_500_000)
    try:
        return await run_in_threadpool(
            local_vision.frame,
            session_id,
            data,
            timestamp,
            sequence,
            mode,
            confidence,
            face_confidence,
            nms,
        )
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc


@router.post("/transcode")
async def transcode(
    request: Request, extension: Literal["mp4", "mov", "m4v", "webm", "mkv", "avi"]
):
    binary = os.getenv("LEXFLOW_FFMPEG", "")
    if not binary or not Path(binary).is_file():
        raise HTTPException(503, "本地转码工具未配置。")
    if not transcoding.acquire(blocking=False):
        raise HTTPException(429, "已有转码任务进行中。")
    directory = Path(tempfile.mkdtemp(prefix="lexflow-video-"))
    try:
        source = directory / f"input.{extension}"
        total = 0
        with source.open("wb") as output:
            async for chunk in request.stream():
                total += len(chunk)
                if total > 200 * 1024 * 1024:
                    raise HTTPException(413, "转码文件上限为 200 MB。")
                output.write(chunk)
        target = directory / "preview.webm"
        result = await run_in_threadpool(
            subprocess.run,
            [
                binary,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-protocol_whitelist",
                "file,pipe",
                "-format_whitelist",
                "mov,matroska,webm,avi",
                "-i",
                str(source),
                "-t",
                "180",
                "-map",
                "0:v:0",
                "-an",
                "-vf",
                "scale=960:540:force_original_aspect_ratio=decrease",
                "-c:v",
                "libvpx",
                "-deadline",
                "realtime",
                "-cpu-used",
                "8",
                "-threads",
                "2",
                "-b:v",
                "1800k",
                "-y",
                str(target),
            ],
            capture_output=True,
            timeout=90,
        )
        if result.returncode or not target.exists():
            raise HTTPException(422, "无法转码此视频，请检查文件编码或更换文件。")
        return FileResponse(
            target,
            media_type="video/webm",
            background=BackgroundTask(shutil.rmtree, directory, ignore_errors=True),
        )
    except BaseException as exc:
        shutil.rmtree(directory, ignore_errors=True)
        if isinstance(exc, subprocess.TimeoutExpired):
            raise HTTPException(408, "转码超过 90 秒，请选择更短的视频。") from exc
        raise
    finally:
        transcoding.release()
