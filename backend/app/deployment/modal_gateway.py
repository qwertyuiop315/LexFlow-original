"""A streaming public gateway for one private, loopback LexFlow process.

There is deliberately no Modal SDK dependency here. The deployment supplies its
process lifecycle and durable-volume commit callbacks. Authentication and local
vision guards remain in the unmodified application behind this gateway.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import logging
import re
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

logger = logging.getLogger(__name__)
_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "forwarded",
    "via",
    "x-real-ip",
}
_CACHE_HEADERS = {
    "cache-control",
    "pragma",
    "expires",
    "age",
    "etag",
    "last-modified",
    "if-none-match",
    "if-modified-since",
    "if-match",
    "if-unmodified-since",
}
_NO_CACHE = {
    "Cache-Control": "no-store, no-cache, max-age=0, must-revalidate",
    "Pragma": "no-cache",
    "Expires": "0",
}
_CREATION_PATHS = {
    "/vision/forensics/runs",
    "/vision/comparisons/runs",
    "/vision/comparisons",
}
_DETAIL_PATH = re.compile(r"^/vision/(?:forensics|comparisons)/runs/[a-zA-Z0-9-]{1,128}$")
_SAFE_ID = re.compile(r"^[a-zA-Z0-9-]{1,128}$")
_TERMINAL = {"complete", "completed", "failed", "cancelled", "canceled", "error"}


class _BodyTooLarge(Exception):
    pass


def _filtered_headers(raw_headers: list[tuple[bytes, bytes]]) -> list[tuple[bytes, bytes]]:
    """Remove proxy metadata, including headers named by Connection itself."""
    connection_tokens = {
        token.strip().lower()
        for key, value in raw_headers
        if key.lower() == b"connection"
        for token in value.decode("latin-1").split(",")
    }
    blocked = _HOP_HEADERS | _CACHE_HEADERS | connection_tokens
    return [
        (key, value)
        for key, value in raw_headers
        if key.decode("latin-1").lower() not in blocked
        and not key.lower().startswith(b"x-forwarded-")
    ]


async def _invoke(callback: Callable[[], Any] | None) -> None:
    if callback is None:
        return
    if inspect.iscoroutinefunction(callback):
        await callback()
    else:
        result = await run_in_threadpool(callback)
        if inspect.isawaitable(result):
            await result


def create_gateway(
    *,
    start_backend: Callable[[], Any] | None = None,
    stop_backend: Callable[[], Any] | None = None,
    commit_volume: Callable[[], Any] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    upstream_url: str = "http://127.0.0.1:8000",
    poll_interval: float = 1.0,
    task_timeout: float = 3300.0,
    max_request_bytes: int = 1005 * 1024 * 1024,
    max_json_bytes: int = 32 * 1024 * 1024,
) -> Starlette:
    """Forward /api to core without granting credentials or weakening guards.

    Uploads are streamed with an aggregate bound allowing five 200 MB videos;
    core still enforces the individual file limits. JSON records are bounded;
    media and ZIP downloads are streamed. A 202 background task remains part of
    the ASGI invocation until inference reaches a persisted terminal state.
    """
    upstream = httpx.URL(upstream_url)
    if upstream.scheme != "http" or upstream.host not in {"127.0.0.1", "::1"}:
        raise ValueError("The core must be a private loopback HTTP service")
    if poll_interval < 0 or task_timeout <= 0 or min(max_request_bytes, max_json_bytes) <= 0:
        raise ValueError("Gateway limits must be positive")
    commit_lock = asyncio.Lock()

    async def persist() -> None:
        # Serialize snapshots from simultaneous polling and mutation requests.
        async with commit_lock:
            await _invoke(commit_volume)

    @asynccontextmanager
    async def lifespan(app: Starlette):
        try:
            await _invoke(start_backend)
            async with httpx.AsyncClient(
                transport=transport,
                timeout=httpx.Timeout(3600.0, connect=30.0),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                app.state.upstream_client = client
                yield
        finally:
            await _invoke(stop_backend)

    def target(path: bytes, query: bytes = b"") -> httpx.URL:
        return upstream.copy_with(raw_path=path + (b"?" + query if query else b""))

    def response_headers(
        response: httpx.Response, *, decoded: bool = False
    ) -> list[tuple[bytes, bytes]]:
        headers = _filtered_headers(list(response.headers.raw))
        if decoded:
            headers = [
                (k, v)
                for k, v in headers
                if k.lower() not in {b"content-length", b"content-encoding"}
            ]
        return headers + [
            (key.lower().encode(), value.encode()) for key, value in _NO_CACHE.items()
        ]

    async def read_json(response: httpx.Response) -> tuple[bytes, Any]:
        data = bytearray()
        async for chunk in response.aiter_bytes():
            if len(data) + len(chunk) > max_json_bytes:
                raise _BodyTooLarge("Upstream task record exceeds the JSON limit")
            data.extend(chunk)
        content = bytes(data)
        return content, json.loads(content)

    async def follow_task(
        client: httpx.AsyncClient, path: str, headers: list[tuple[bytes, bytes]]
    ) -> None:
        """Awaited by Starlette after sending 202, keeping the Modal input alive."""
        try:
            deadline = time.monotonic() + task_timeout
            while time.monotonic() < deadline:
                try:
                    async with client.stream(
                        "GET", target(path.encode()), headers=headers, timeout=30.0
                    ) as response:
                        if response.status_code >= 500 or response.status_code == 429:
                            logger.warning(
                                "Retrying task poll %s after HTTP %s", path, response.status_code
                            )
                            await asyncio.sleep(max(poll_interval, 0.1))
                            continue
                        if response.status_code != 200:
                            raise RuntimeError(f"Task poll returned HTTP {response.status_code}")
                        _, record = await read_json(response)
                except httpx.HTTPError:
                    logger.warning(
                        "Retrying task poll %s after a connection failure", path, exc_info=True
                    )
                    await asyncio.sleep(max(poll_interval, 0.1))
                    continue
                if (
                    isinstance(record, dict)
                    and record.get("state", record.get("status")) in _TERMINAL
                ):
                    await persist()
                    return
                await asyncio.sleep(poll_interval)
            raise TimeoutError(
                "Inference did not reach a persisted terminal state before the gateway deadline"
            )
        except Exception:
            # The 202 has already been sent: report failure honestly in server logs.
            logger.exception("Accepted task %s has not been durably saved at completion", path)

    async def proxy(request: Request) -> Response:
        path = request.scope["path"]
        if not path.startswith("/api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404, headers=_NO_CACHE)
        length = request.headers.get("content-length")
        if length is not None:
            try:
                size = int(length)
                if size < 0:
                    raise ValueError()
            except ValueError:
                return JSONResponse(
                    {"detail": "Invalid Content-Length"}, status_code=400, headers=_NO_CACHE
                )
            if size > max_request_bytes:
                return JSONResponse(
                    {"detail": "Upload exceeds the request limit"},
                    status_code=413,
                    headers=_NO_CACHE,
                )

        async def body():
            received = 0
            async for chunk in request.stream():
                received += len(chunk)
                if received > max_request_bytes:
                    raise _BodyTooLarge()
                yield chunk

        client = request.app.state.upstream_client
        headers = _filtered_headers(list(request.headers.raw))
        headers = [(k, v) for k, v in headers if k.lower() != b"accept-encoding"]
        headers += [
            (b"accept-encoding", b"identity"),
            (b"cache-control", b"no-store"),
            (b"pragma", b"no-cache"),
        ]
        raw_path = request.scope.get("raw_path", path.encode()).split(b"?", 1)[0]
        # scope.path is decoded; use raw_path to preserve escaped filenames.
        if not raw_path.startswith(b"/api/"):
            return JSONResponse({"detail": "Invalid API path"}, status_code=400, headers=_NO_CACHE)
        core_path = path[4:]
        try:
            upstream_request = client.build_request(
                request.method,
                target(raw_path[4:], request.scope.get("query_string", b"")),
                headers=headers,
                content=body(),
            )
            response = await client.send(upstream_request, stream=True)
        except _BodyTooLarge:
            return JSONResponse(
                {"detail": "Upload exceeds the request limit"}, status_code=413, headers=_NO_CACHE
            )
        except ClientDisconnect:
            return JSONResponse(
                {"detail": "Upload disconnected"}, status_code=400, headers=_NO_CACHE
            )
        except httpx.HTTPError:
            logger.exception("Private LexFlow service is unavailable")
            return JSONResponse(
                {"detail": "Backend unavailable"}, status_code=503, headers=_NO_CACHE
            )

        successful = 200 <= response.status_code < 300
        mutation = request.method not in {"GET", "HEAD", "OPTIONS"}
        accepted_task = (
            request.method == "POST"
            and core_path in _CREATION_PATHS
            and response.status_code == 202
        )
        task_record = (
            request.method == "GET" and bool(_DETAIL_PATH.fullmatch(core_path)) and successful
        )
        if accepted_task or task_record:
            try:
                content, record = await read_json(response)
                status = response.status_code
                raw_headers = response_headers(response, decoded=True)
            except (ValueError, _BodyTooLarge, httpx.HTTPError):
                logger.exception("Invalid task record returned by private LexFlow service")
                return JSONResponse(
                    {"detail": "Invalid backend task record"}, status_code=502, headers=_NO_CACHE
                )
            finally:
                await response.aclose()
            background = None
            if accepted_task:
                run_id = record.get("id") if isinstance(record, dict) else None
                if not isinstance(run_id, str) or not _SAFE_ID.fullmatch(run_id):
                    return JSONResponse(
                        {"detail": "Invalid backend task identifier"},
                        status_code=502,
                        headers=_NO_CACHE,
                    )
                base = (
                    "/vision/comparisons/runs"
                    if "comparisons" in core_path
                    else "/vision/forensics/runs"
                )
                poll_headers = [
                    (k, v)
                    for k, v in headers
                    if k.lower() not in {b"content-length", b"content-type"}
                ]
                background = BackgroundTask(follow_task, client, f"{base}/{run_id}", poll_headers)
            terminal = (
                isinstance(record, dict) and record.get("state", record.get("status")) in _TERMINAL
            )
            if accepted_task or terminal:
                try:
                    await persist()
                except Exception:
                    logger.exception("Task %s could not be durably saved", core_path)
                    return JSONResponse(
                        {"detail": "Persistence failed; task data is not confirmed saved"},
                        status_code=503,
                        headers=_NO_CACHE,
                        background=background,
                    )
            result = Response(content, status_code=status, background=background)
            result.raw_headers = raw_headers
            return result

        if successful and mutation:
            try:
                await persist()
            except Exception:
                await response.aclose()
                logger.exception(
                    "Mutation %s %s could not be durably saved", request.method, core_path
                )
                return JSONResponse(
                    {"detail": "Persistence failed; changes are not confirmed saved"},
                    status_code=503,
                    headers=_NO_CACHE,
                )

        result = StreamingResponse(
            response.aiter_raw(),
            status_code=response.status_code,
            background=BackgroundTask(response.aclose),
        )
        result.raw_headers = response_headers(response)
        return result

    return Starlette(
        routes=[
            Route(
                "/{path:path}",
                proxy,
                methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            )
        ],
        lifespan=lifespan,
    )
