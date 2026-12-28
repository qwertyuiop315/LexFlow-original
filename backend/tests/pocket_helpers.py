"""移交的几个测试共用：建一次移交，随手造公钥和密文。"""

from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import PocketAdvice, PocketFile, PocketHandoff

client = TestClient(app)


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def phone_key(form: PublicFormat = PublicFormat.UncompressedPoint) -> str:
    public = ec.generate_private_key(ec.SECP256R1()).public_key()
    return b64(public.public_bytes(Encoding.X962, form))


def sealed(size: int = 64) -> dict[str, str]:
    return {"nonce": b64(os.urandom(12)), "ciphertext": b64(os.urandom(size))}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class Handoff:
    """一次移交，两边的令牌都在手上。"""

    def __init__(self) -> None:
        opened = client.post("/pocket/handoffs")
        assert opened.status_code == 201
        self.opened = opened.json()
        self.url = f"/pocket/handoffs/{self.opened['session']}"
        self.desktop = bearer(self.opened["desktop_token"])
        self.phone: dict[str, str] = {}

    def deliver(self, **changes: object):
        body = {"phone_key": phone_key(), "sealed": sealed(), **changes}
        answer = client.put(f"{self.url}/case", json=body)
        if answer.is_success:
            self.phone = bearer(answer.json()["phone_token"])
        return answer

    def send_file(self, material: str, content: bytes):
        return client.put(f"{self.url}/files/{material}", content=content, headers=self.phone)

    def take_file(self, material: str):
        return client.get(f"{self.url}/files/{material}", headers=self.desktop)

    def status(self) -> dict:
        return client.get(self.url, headers=self.desktop).json()

    def stored(self) -> tuple[PocketHandoff, int]:
        """数据库里现在还有什么：这次移交的记录，和意见的条数。"""
        with SessionLocal() as db:
            row = db.get(PocketHandoff, self.opened["session"])
            return row, db.query(PocketAdvice).filter_by(session=self.opened["session"]).count()

    def stored_pieces(self) -> int:
        """数据库里现在还有几段原文件。"""
        with SessionLocal() as db:
            return db.query(PocketFile).filter_by(session=self.opened["session"]).count()
