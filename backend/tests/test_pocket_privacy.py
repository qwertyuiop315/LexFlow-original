"""不该留下、不该说出去的：令牌只存指纹，日志里没有密文和会话号，局域网地址只告诉附近的人。"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal, drop_row_from_error
from app.main import app
from app.models import PocketAdvice, PocketHandoff
from app.services.pocket import network
from tests.pocket_helpers import Handoff, sealed


def test_only_token_fingerprints_are_stored() -> None:
    handoff = Handoff()
    handoff.deliver()
    row, _ = handoff.stored()
    values = {str(getattr(row, column.name)) for column in PocketHandoff.__table__.columns}
    tokens = {
        headers["Authorization"].removeprefix("Bearer ")
        for headers in (handoff.desktop, handoff.phone)
    }
    assert all(len(token) >= 43 for token in tokens)
    assert not values & tokens


# ---- 日志 ----


def test_database_errors_do_not_carry_ciphertext() -> None:
    """数据库出错时，整段报错都会写进日志。"""
    ciphertext = sealed()["ciphertext"]
    with SessionLocal() as db, pytest.raises(IntegrityError) as caught:
        db.add(PocketAdvice(session=None, nonce="n", ciphertext=ciphertext))
        db.flush()
    assert ciphertext[:20] not in "".join(traceback.format_exception(caught.value))


def test_postgres_errors_do_not_list_the_row() -> None:
    """只有 PostgreSQL 会在 DETAIL 里列出出错那一行；这里用的是 SQLite，所以直接试那个钩子。"""
    error = Exception("null value in column\nDETAIL:  Failing row contains (密文).\n")
    drop_row_from_error(SimpleNamespace(original_exception=error, sqlalchemy_exception=None))
    assert str(error) == "null value in column"


def test_access_log_keeps_only_six_characters_of_the_session(
    caplog: pytest.LogCaptureFixture,
) -> None:
    line = '%s - "%s %s HTTP/%s" %d'  # uvicorn 写访问日志用的格式
    with caplog.at_level(logging.INFO, logger="uvicorn.access"):
        for path in ("/pocket/handoffs/abcdef0123456789xyz/advice", "/cases/12"):
            logging.getLogger("uvicorn.access").info(line, "10.0.0.2:1", "GET", path, "1.1", 200)
    assert "/pocket/handoffs/abcdef…/advice" in caplog.text
    assert "0123456789xyz" not in caplog.text
    assert "/cases/12 " in caplog.text


# ---- 局域网地址 ----


def visitor(host: str, **scene: object) -> TestClient:
    """从指定地址直接连过来的人。"""

    async def connected(scope: dict, receive: Callable, send: Callable) -> Awaitable[None]:
        return await app({**scope, "client": (host, 50000), **scene}, receive, send)

    return TestClient(connected)


@pytest.mark.parametrize(
    ("host", "forwarded", "environment", "expected"),
    [
        ("127.0.0.1", "", "development", ["http://192.168.1.5:80"]),
        ("192.168.1.23", "", "development", ["http://192.168.1.5:80"]),
        ("127.0.0.1", "192.168.1.23, 127.0.0.1", "development", ["http://192.168.1.5:80"]),
        ("8.8.8.8", "", "development", []),
        # 网页和后端在同一台机器上时，直接连过来的总是本机，要看代理报上来的地址。
        ("127.0.0.1", "8.8.8.8", "development", []),
        ("127.0.0.1", "192.168.1.23, 8.8.8.8", "development", []),
        ("127.0.0.1", "", "production", []),
    ],
)
def test_lan_address_is_only_for_people_nearby(
    host: str,
    forwarded: str,
    environment: str,
    expected: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LEXFLOW_ENV", environment)
    monkeypatch.setattr(network, "_own_hosts", lambda: ["192.168.1.5"])
    monkeypatch.setattr(network, "_phone_can_reach", lambda *_: True)
    headers = {"X-Forwarded-For": forwarded} if forwarded else {}
    opened = visitor(host).post("/pocket/handoffs", headers=headers).json()
    assert opened["addresses"] == expected


def test_lan_address_must_really_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    """服务只对本机开放时，手机连不上，给了地址反而误导人。"""

    class Connection:
        def close(self) -> None: ...

    open_ports = {("192.168.1.5", 8000), ("8.8.8.8", 8000)}

    def connect(address: tuple[str, int], timeout: float) -> Connection:
        if address not in open_ports:
            raise ConnectionRefusedError
        return Connection()

    monkeypatch.setattr(network, "_own_hosts", lambda: ["192.168.1.5", "8.8.8.8"])
    monkeypatch.setattr(network.socket, "create_connection", connect)
    assert network.lan_addresses(["127.0.0.1"], 8000) == ["http://192.168.1.5:8000"]
    assert network.lan_addresses(["127.0.0.1"], 8001) == []


def test_opening_works_when_the_host_does_not_tell_its_port() -> None:
    opened = visitor("127.0.0.1", server=None).post("/pocket/handoffs")
    assert (opened.status_code, opened.json()["addresses"]) == (201, [])
