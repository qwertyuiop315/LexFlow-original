"""移交接口收发的数据。字段名和手机端 HandoffDesk.kt 一致。"""

from __future__ import annotations

import base64
import re
from datetime import datetime
from typing import Annotated, Literal

from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import AfterValidator, BaseModel

NONCE_BYTES = 12
TAG_BYTES = 16
PUBLIC_KEY_BYTES = 65

_BASE64URL = re.compile(r"[A-Za-z0-9_-]+")


def _decode(text: str) -> bytes:
    """两端都用不带补位的 URL 安全写法。标准写法里的 + 和 / 手机解不开，这里就要拦下。"""
    if not _BASE64URL.fullmatch(text):
        raise ValueError("不是 URL 安全的 base64")
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _public_key(text: str) -> str:
    raw = _decode(text)
    if len(raw) != PUBLIC_KEY_BYTES:
        raise ValueError("公钥应当是 65 字节的未压缩点")
    # 点不在曲线上时会抛 ValueError。
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), raw)
    return text


def _nonce(text: str) -> str:
    if len(_decode(text)) != NONCE_BYTES:
        raise ValueError("nonce 应当是 12 字节")
    return text


def _ciphertext(text: str) -> str:
    if len(_decode(text)) <= TAG_BYTES:
        raise ValueError("密文不完整")
    return text


class Sealed(BaseModel):
    """一包密文。服务器只看长度和写法，看不到内容。"""

    nonce: Annotated[str, AfterValidator(_nonce)]
    ciphertext: Annotated[str, AfterValidator(_ciphertext)]

    @property
    def size(self) -> int:
        return len(self.ciphertext) * 3 // 4


class CaseDelivery(BaseModel):
    phone_key: Annotated[str, AfterValidator(_public_key)]
    sealed: Sealed


class PhoneReceipt(BaseModel):
    phone_token: str


class AdviceBox(BaseModel):
    advice: list[Sealed]


class HandoffOpened(BaseModel):
    session: str
    expires_at: datetime
    desktop_token: str
    addresses: list[str]


class StoredFile(BaseModel):
    """一份收全了的原文件。编号就是材料编号，大小按密文算。"""

    id: str
    bytes: int


class HandoffStatus(BaseModel):
    status: Literal["waiting", "received", "expired"]
    expires_at: datetime
    advice_sent: int = 0
    phone_key: str | None = None
    sealed: Sealed | None = None
    files: list[StoredFile] = []


class AdviceCount(BaseModel):
    advice_sent: int
