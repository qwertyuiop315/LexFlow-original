"""手机一起交来的原文件。中转时服务器只经手密文。

密文放在数据库里，不另外存成文件：结束或到期时和材料在同一个事务里删掉，不会漏下；
SQLite 和 PostgreSQL 一样用，没有固定磁盘的云函数也能用。代价是库会变大，所以限了大小和份数。
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import BinaryIO

from fastapi import HTTPException
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from ...database import SessionLocal
from ...models import PocketFile
from . import handoffs
from .schemas import NONCE_BYTES, TAG_BYTES

# 手机和这里都按一小段一小段收发，不把整份放进内存。
PIECE_BYTES = 1024 * 1024
SEALING_BYTES = NONCE_BYTES + TAG_BYTES
MAX_FILE_BYTES = 30 * 1024 * 1024 + SEALING_BYTES
MAX_FILE_COUNT = 5


def check(db: Session, session: str, token: str, material: str) -> None:
    """开始收之前先看能不能收，不认识的人传来的一个字节也不收。"""
    _admit(db, session, token, material)
    db.rollback()  # 收一份可能要几分钟，这期间不占着数据库连接


def add(db: Session, session: str, token: str, material: str, sealed: BinaryIO) -> None:
    """存下收全的一份。同一份又传来一次，以后一次为准：手机没等到答复就会重传。"""
    if sealed.seek(0, os.SEEK_END) <= SEALING_BYTES:
        raise HTTPException(422, "这份原文件没有传全，请再传一次。")
    sealed.seek(0)
    handoffs.hold(db, session)
    _admit(db, session, token, material)
    db.execute(delete(PocketFile).where(*_this(session, material)))
    while piece := sealed.read(PIECE_BYTES):
        db.execute(insert(PocketFile).values(session=session, material=material, content=piece))
    db.commit()


def read(db: Session, session: str, token: str, material: str) -> Iterator[bytes]:
    """电脑取一份，按存的先后一段一段给。"""
    handoffs.find_live(db, session, token, "desktop")
    pieces = db.scalars(
        select(PocketFile.id).where(*_this(session, material)).order_by(PocketFile.id)
    )
    if not (order := pieces.all()):
        raise HTTPException(404, "这份原文件还没有传过来。")
    return _contents(order)


def _contents(order: list[int]) -> Iterator[bytes]:
    with SessionLocal() as db:  # 开始发送时，请求自己的数据库会话已经关了
        for piece in order:
            yield db.scalar(select(PocketFile.content).where(PocketFile.id == piece))


def _admit(db: Session, session: str, token: str, material: str) -> None:
    handoffs.find_live(db, session, token, "phone")
    others = {file.id for file in handoffs.stored_files(db, session)} - {material}
    if len(others) >= MAX_FILE_COUNT:
        raise HTTPException(413, f"一次移交最多带 {MAX_FILE_COUNT} 份原文件。")


def _this(session: str, material: str) -> tuple:
    return PocketFile.session == session, PocketFile.material == material
