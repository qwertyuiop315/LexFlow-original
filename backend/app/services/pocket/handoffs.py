"""移交：在电脑和手机之间转交密文。

服务器只经手密文，令牌只存 SHA-256。二维码 5 分钟内有效，配上以后最多留 72 小时；
到期或者任何一方结束，材料、原文件和意见的密文都真的删掉，不是只做标记；
工作台为这次移交做的检测记录和它存下的原文件也跟着删，不管那边的页面还开没开着。
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ...clock import utc_now
from ...database import SessionLocal
from ...models import PocketAdvice, PocketFile, PocketHandoff
from .. import forensic_runs
from .schemas import CaseDelivery, HandoffStatus, Sealed, StoredFile

logger = logging.getLogger(__name__)

PAIRING_TIME = timedelta(minutes=5)
KEEP_TIME = timedelta(hours=72)
# 密文删掉以后，只剩令牌指纹的空壳再留一个月：另一方晚些时候才来结束，也能得到「已经删掉」的答复。
SHELL_TIME = timedelta(days=30)
CLEAR_EVERY_SECONDS = 600

MAX_CASE_BYTES = 2 * 1024 * 1024
MAX_ADVICE_BYTES = 1024 * 1024
MAX_ADVICE_COUNT = 50


def open_handoff(db: Session) -> tuple[PocketHandoff, str]:
    """电脑建一次移交。返回移交和电脑令牌，令牌只在这时给出一次。"""
    clear_expired(db)
    desktop_token = secrets.token_urlsafe(32)
    handoff = PocketHandoff(
        session=secrets.token_urlsafe(16),
        desktop_token_hash=_digest(desktop_token),
        expires_at=_from_now(PAIRING_TIME),
    )
    db.add(handoff)
    db.commit()
    return handoff, desktop_token


def receive_case(db: Session, session: str, delivery: CaseDelivery) -> str:
    """收下手机交来的材料，返回手机令牌。只收一次。

    上次的应答可能丢在路上，手机没拿到令牌，就取不回意见，也删不掉密文。
    所以一字不差的同一份再交来时，换一个新令牌给它；别的内容不收。
    """
    if delivery.sealed.size > MAX_CASE_BYTES:
        raise HTTPException(413, "这次要交的内容太多了。请去掉一些材料里的文字，再试一次。")
    phone_token = secrets.token_urlsafe(32)
    # 判断和写入放在同一条语句里：两部手机同时扫到这张码，也只有一部能交成。
    accepted = db.execute(
        update(PocketHandoff)
        .where(
            PocketHandoff.session == session,
            PocketHandoff.expires_at > utc_now(),
            PocketHandoff.phone_token_hash.is_(None),
        )
        .values(
            phone_token_hash=_digest(phone_token),
            phone_key=delivery.phone_key,
            nonce=delivery.sealed.nonce,
            ciphertext=delivery.sealed.ciphertext,
            expires_at=_from_now(KEEP_TIME),
        )
    ).rowcount
    db.commit()
    if accepted:
        return phone_token
    handoff = db.get(PocketHandoff, session)
    if handoff and handoff.expires_at > utc_now():
        if _same_case(handoff, delivery):
            handoff.phone_token_hash = _digest(phone_token)
            db.commit()
            return phone_token
        raise HTTPException(409, "这张二维码已经用过了。请在电脑上换一张新的，再扫一次。")
    raise not_found()


def _same_case(handoff: PocketHandoff, delivery: CaseDelivery) -> bool:
    """密文带着随机数和校验码，只有原来那部手机拿得出一模一样的。"""
    sealed = delivery.sealed
    return bool(handoff.ciphertext) and all(
        hmac.compare_digest(stored.encode(), given.encode())
        for stored, given in (
            (handoff.phone_key, delivery.phone_key),
            (handoff.nonce, sealed.nonce),
            (handoff.ciphertext, sealed.ciphertext),
        )
    )


def status(db: Session, session: str, token: str) -> HandoffStatus:
    handoff = _find(db, session, token, "desktop")
    expires_at = handoff.expires_at.replace(tzinfo=UTC)
    if handoff.expires_at <= utc_now():
        return HandoffStatus(status="expired", expires_at=expires_at)
    if not handoff.ciphertext:
        return HandoffStatus(status="waiting", expires_at=expires_at)
    return HandoffStatus(
        status="received",
        expires_at=expires_at,
        advice_sent=_count_advice(db, session),
        phone_key=handoff.phone_key,
        sealed=Sealed(nonce=handoff.nonce, ciphertext=handoff.ciphertext),
        files=stored_files(db, session),
    )


def stored_files(db: Session, session: str) -> list[StoredFile]:
    """已经收全的原文件，按收到的先后。"""
    rows = db.execute(
        select(PocketFile.material, func.sum(func.length(PocketFile.content)))
        .where(PocketFile.session == session)
        .group_by(PocketFile.material)
        .order_by(func.min(PocketFile.id))
    )
    return [StoredFile(id=material, bytes=size) for material, size in rows]


def add_advice(db: Session, session: str, token: str, sealed: Sealed) -> int:
    """追加一条意见，返回一共送回了几条。"""
    hold(db, session)
    handoff = find_live(db, session, token, "desktop")
    if not handoff.ciphertext:
        raise HTTPException(409, "手机还没有把材料交过来，现在不能送意见。")
    if sealed.size > MAX_ADVICE_BYTES:
        raise HTTPException(413, "这条意见太长了。请分成几次发。")
    count = _count_advice(db, session)
    if count >= MAX_ADVICE_COUNT:
        raise HTTPException(413, f"一次移交最多送回 {MAX_ADVICE_COUNT} 条意见。")
    db.add(PocketAdvice(session=session, nonce=sealed.nonce, ciphertext=sealed.ciphertext))
    db.commit()
    return count + 1


def take_advice(db: Session, session: str, token: str) -> list[Sealed]:
    """手机取意见。每次都从第一条给起：手机按条数跳过取过的，所以顺序不能变，也不能少。"""
    find_live(db, session, token, "phone")
    rows = db.scalars(
        select(PocketAdvice).where(PocketAdvice.session == session).order_by(PocketAdvice.id)
    )
    return [Sealed(nonce=row.nonce, ciphertext=row.ciphertext) for row in rows]


def close(db: Session, session: str, token: str) -> None:
    """哪一方都能结束。重复结束也算成功：手机要得到成功的答复，才会删掉自己那份存根。"""
    handoff = _find(db, session, token, "desktop", "phone")
    handoff.expires_at = min(handoff.expires_at, utc_now())
    db.flush()
    clear_expired(db)


def clear_expired(db: Session) -> None:
    """删掉到期移交的全部密文。没等到手机的整条删掉；配上过的留下空壳，再按 SHELL_TIME 删。"""
    now = utc_now()
    # 先清移交，再删意见和原文件：有一条正在送的话，会等它送完再一起删。
    db.execute(
        update(PocketHandoff)
        .where(PocketHandoff.expires_at <= now, PocketHandoff.ciphertext.is_not(None))
        .values(phone_key=None, nonce=None, ciphertext=None)
    )
    expired = select(PocketHandoff.session).where(PocketHandoff.expires_at <= now)
    for table in (PocketAdvice, PocketFile):
        db.execute(delete(table).where(table.session.in_(expired)))
    never_paired = PocketHandoff.phone_token_hash.is_(None)
    shell_is_old = PocketHandoff.expires_at <= now - SHELL_TIME
    db.execute(
        delete(PocketHandoff).where(PocketHandoff.expires_at <= now, never_paired | shell_is_old)
    )
    db.commit()
    alive = select(PocketHandoff.session).where(PocketHandoff.expires_at > now)
    forensic_runs.end_handoffs(set(db.scalars(alive)))


async def keep_clearing() -> None:
    """没有人来请求时也按时删。按需启动的云函数没有常驻进程，靠下一次建移交时补删。"""

    def clear() -> None:
        with SessionLocal() as db:
            clear_expired(db)

    while True:
        try:
            await run_in_threadpool(clear)
        except (SQLAlchemyError, OSError):
            logger.exception("到期的移交这一轮没有删掉，下一轮再试")
        await asyncio.sleep(CLEAR_EVERY_SECONDS)


def _find(db: Session, session: str, token: str, *sides: str) -> PocketHandoff:
    """令牌不对和会话不存在给同一个答复，不透露有没有这次移交。"""
    handoff = db.get(PocketHandoff, session)
    known = [getattr(handoff, f"{side}_token_hash", None) or "" for side in sides]
    given = _digest(token)
    if not any(hmac.compare_digest(value, given) for value in known):
        raise not_found()
    return handoff


def hold(db: Session, session: str) -> None:
    """往移交里添东西之前先占住它，再看它还在不在。

    另一方正好来结束，新添的也不会漏删；两份一起到，先后也不会乱。
    SQLite 没有 FOR UPDATE，所以用一次不改内容的写入来占。
    """
    db.execute(
        update(PocketHandoff)
        .where(PocketHandoff.session == session)
        .values(expires_at=PocketHandoff.expires_at)
    )


def find_live(db: Session, session: str, token: str, side: str) -> PocketHandoff:
    handoff = _find(db, session, token, side)
    if handoff.expires_at <= utc_now():
        raise not_found()
    return handoff


def not_found() -> HTTPException:
    return HTTPException(
        404, "这次移交已经结束或过期。还需要的话，请在电脑上打开「接手一件事」，重新扫码。"
    )


def _count_advice(db: Session, session: str) -> int:
    return db.scalar(
        select(func.count()).select_from(PocketAdvice).where(PocketAdvice.session == session)
    )


def _from_now(duration: timedelta) -> datetime:
    # 二维码里的时间只到秒，这里也取整，两边才一致。
    return (utc_now() + duration).replace(microsecond=0)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
