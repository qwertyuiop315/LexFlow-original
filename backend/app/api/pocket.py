"""LexFlow 手机端用的接口：移交、云端润色、法规库下发。

手机没有工作台口令，移交靠会话号和令牌，所以只有电脑上建移交要口令（见 main.py）。
报错一律是 {"detail": "一句话"}，手机会原样显示给用户。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import UTC
from tempfile import SpooledTemporaryFile
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.types import Message

from ..database import get_db
from ..services.pocket import files, handoffs, knowledge, network
from ..services.pocket.polish import Polished, PolishRequest, polish
from ..services.pocket.schemas import (
    AdviceBox,
    AdviceCount,
    CaseDelivery,
    HandoffOpened,
    HandoffStatus,
    PhoneReceipt,
    Sealed,
)

# 放得下 2 MB 密文转成的 base64。更细的上限由各接口自己把关。
MAX_BODY_BYTES = 3 * 1024 * 1024


class PocketRoute(APIRoute):
    """限制请求大小，并把「格式不对」也变成一句看得懂的话。"""

    max_bytes = MAX_BODY_BYTES
    too_big = "发来的内容太大了，请少选一些再试。"

    def get_route_handler(self) -> Callable:
        handle = super().get_route_handler()

        async def answer(request: Request) -> Response:
            received = 0

            async def receive() -> Message:
                nonlocal received
                message = await request.receive()
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(413, self.too_big)
                return message

            try:
                response = await handle(Request(request.scope, receive))
            except RequestValidationError as error:
                raise HTTPException(422, "发来的内容格式不对，请更新应用后再试。") from error
            # 令牌和密文不能留在浏览器或中间代理的缓存里。
            response.headers.setdefault("Cache-Control", "no-store")
            return response

        return answer


class FileRoute(PocketRoute):
    """原文件比别的内容大得多，单独放宽。"""

    max_bytes = files.MAX_FILE_BYTES
    too_big = "原文件不能超过 30 MB。请换一份小一点的，或者截一段再传。"


@asynccontextmanager
async def _clearing(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(handoffs.keep_clearing())
    yield
    task.cancel()


router = APIRouter(prefix="/pocket", tags=["pocket"], route_class=PocketRoute, lifespan=_clearing)
file_router = APIRouter(prefix="/handoffs/{session}/files/{material}", route_class=FileRoute)


def _shorten_session(record: logging.LogRecord) -> bool:
    """访问日志会记下完整路径，会话号只留前 6 位。"""
    if isinstance(record.args, tuple):
        record.args = tuple(
            re.sub(r"(/pocket/handoffs/[^/?]{6})[^/?]+", r"\1…", item)
            if isinstance(item, str)
            else item
            for item in record.args
        )
    return True


logging.getLogger("uvicorn.access").addFilter(_shorten_session)


def _session(session: str) -> str:
    """写法不对的会话号一定不存在，不用去查；PostgreSQL 遇到空字符还会直接出错。"""
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", session):
        raise handoffs.not_found()
    return session


def _token(authorization: Annotated[str, Header()] = "") -> str:
    return authorization.removeprefix("Bearer ")


def _hops(request: Request) -> list[str]:
    """请求一路经过的地址，从远到近：代理报上来的，加上直接连过来的。"""
    forwarded = ",".join(request.headers.getlist("X-Forwarded-For"))
    nearest = request.client.host if request.client else ""
    return [*(part.strip() for part in forwarded.split(",") if part.strip()), nearest]


def _cached(request: Request, content: bytes) -> Response:
    """内容没变就回 304，手机不用再下一遍。"""
    etag = f'"{hashlib.sha256(content).hexdigest()}"'
    headers = {"ETag": etag, "Cache-Control": "no-cache"}
    if etag in request.headers.get("If-None-Match", ""):
        return Response(status_code=304, headers=headers)
    return Response(content, media_type="application/json", headers=headers)


SessionId = Annotated[str, Depends(_session)]
MaterialId = Annotated[str, Path(pattern="^[A-Za-z0-9_-]{1,64}$")]
Token = Annotated[str, Depends(_token)]
Hops = Annotated[list[str], Depends(_hops)]
Database = Annotated[Session, Depends(get_db)]


@router.post("/handoffs", status_code=201)
def open_handoff(request: Request, hops: Hops, db: Database) -> HandoffOpened:
    """电脑建一次移交。"""
    handoff, desktop_token = handoffs.open_handoff(db)
    server = request.scope.get("server")  # 有的托管平台不提供
    return HandoffOpened(
        session=handoff.session,
        expires_at=handoff.expires_at.replace(tzinfo=UTC),
        desktop_token=desktop_token,
        addresses=network.lan_addresses(hops, server[1]) if server else [],
    )


@router.get("/handoffs/{session}")
def handoff_status(session: SessionId, token: Token, db: Database) -> HandoffStatus:
    """电脑查进展：等手机、已收到（带密文和收全了的原文件）、已过期。"""
    return handoffs.status(db, session, token)


@router.put("/handoffs/{session}/case")
def receive_case(session: SessionId, delivery: CaseDelivery, db: Database) -> PhoneReceipt:
    """手机交材料，只收一次。"""
    return PhoneReceipt(phone_token=handoffs.receive_case(db, session, delivery))


@file_router.put("", status_code=204)
async def receive_file(
    request: Request, session: SessionId, material: MaterialId, token: Token, db: Database
):
    """手机传一份加密的原文件：先认人再收，边收边数大小，收全了才存。"""
    await run_in_threadpool(files.check, db, session, token, material)
    with SpooledTemporaryFile(files.PIECE_BYTES) as sealed:
        async for chunk in request.stream():
            sealed.write(chunk)
        await run_in_threadpool(files.add, db, session, token, material, sealed)


@file_router.get("")
def send_file(
    session: SessionId, material: MaterialId, token: Token, db: Database
) -> StreamingResponse:
    """电脑取回一份原文件的密文。"""
    pieces = files.read(db, session, token, material)
    return StreamingResponse(pieces, media_type="application/octet-stream")


router.include_router(file_router)


@router.post("/handoffs/{session}/advice", status_code=201)
def add_advice(session: SessionId, sealed: Sealed, token: Token, db: Database) -> AdviceCount:
    """电脑送一条意见，可以送多次。"""
    return AdviceCount(advice_sent=handoffs.add_advice(db, session, token, sealed))


@router.get("/handoffs/{session}/advice")
def take_advice(session: SessionId, token: Token, db: Database) -> AdviceBox:
    """手机取全部意见，按先后顺序。"""
    return AdviceBox(advice=handoffs.take_advice(db, session, token))


@router.delete("/handoffs/{session}", status_code=204)
def close_handoff(session: SessionId, token: Token, db: Database):
    """哪一方都能结束，密文立刻删掉。"""
    handoffs.close(db, session, token)


@router.post("/assist/polish")
def polish_text(request: PolishRequest, hops: Hops) -> Polished:
    """请大模型把一段话改得更好读。"""
    return polish(request, network.caller(hops))


@router.get("/knowledge", response_model=knowledge.Pack)
def knowledge_pack(request: Request) -> Response:
    """法规库的版本和每个文件的指纹。"""
    return _cached(request, knowledge.pack().model_dump_json().encode())


@router.get("/knowledge/files/{path:path}")
def knowledge_file(path: str, request: Request) -> Response:
    """法规库里一个文件的原文。"""
    content = knowledge.files().get(path)
    if content is None:
        raise HTTPException(404, "法规库里没有这个文件。")
    return _cached(request, content)
