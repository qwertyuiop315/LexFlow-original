"""移交接口：密文原样转交，只收一次，到期或结束就真的删掉，报错都是一句人话。"""

from __future__ import annotations

import base64
import logging
import os
import re
import threading
import time
import traceback
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

import main as mounted
from app.api.pocket import MAX_BODY_BYTES
from app.clock import utc_now
from app.database import SessionLocal, drop_row_from_error
from app.main import app
from app.models import PocketAdvice, PocketHandoff
from app.services.pocket import handoffs, network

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

    def status(self) -> dict:
        return client.get(self.url, headers=self.desktop).json()

    def stored(self) -> tuple[PocketHandoff, int]:
        """数据库里现在还有什么：这次移交的记录，和意见的条数。"""
        with SessionLocal() as db:
            row = db.get(PocketHandoff, self.opened["session"])
            return row, db.query(PocketAdvice).filter_by(session=self.opened["session"]).count()


@pytest.fixture
def later(monkeypatch: pytest.MonkeyPatch) -> Callable[[timedelta], None]:
    def move(by: timedelta) -> None:
        monkeypatch.setattr(handoffs, "utc_now", lambda: utc_now() + by)

    return move


def test_a_handoff_from_start_to_finish() -> None:
    handoff = Handoff()
    assert re.fullmatch(r"[A-Za-z0-9_-]{16,64}", handoff.opened["session"])
    left = datetime.fromisoformat(handoff.opened["expires_at"]) - datetime.now().astimezone()
    assert timedelta(minutes=4) < left <= timedelta(minutes=5)
    assert handoff.status()["status"] == "waiting"

    key, case = phone_key(), sealed()
    assert handoff.deliver(phone_key=key, sealed=case).status_code == 200
    received = handoff.status()
    assert (received["status"], received["phone_key"]) == ("received", key)
    assert received["sealed"] == case
    left = datetime.fromisoformat(received["expires_at"]) - datetime.now().astimezone()
    assert timedelta(hours=71) < left <= timedelta(hours=72)

    first, second = sealed(), sealed()
    for count, advice in enumerate([first, second], start=1):
        sent = client.post(f"{handoff.url}/advice", json=advice, headers=handoff.desktop)
        assert (sent.status_code, sent.json()) == (201, {"advice_sent": count})
    assert handoff.status()["advice_sent"] == 2

    # 手机按条数跳过取过的，所以每次都要从头给，顺序不变。
    for _ in range(2):
        taken = client.get(f"{handoff.url}/advice", headers=handoff.phone)
        assert taken.json() == {"advice": [first, second]}
    assert taken.headers["cache-control"] == "no-store"

    assert client.delete(handoff.url, headers=handoff.phone).status_code == 204


def test_only_the_first_delivery_counts() -> None:
    handoff = Handoff()
    case = sealed()
    handoff.deliver(sealed=case)
    again = client.put(f"{handoff.url}/case", json={"phone_key": phone_key(), "sealed": sealed()})
    assert again.status_code == 409
    assert "已经用过" in again.json()["detail"]
    assert handoff.status()["sealed"] == case


def test_advice_has_to_wait_for_the_case() -> None:
    handoff = Handoff()
    early = client.post(f"{handoff.url}/advice", json=sealed(), headers=handoff.desktop)
    assert early.status_code == 409


# ---- 到期和结束 ----


def test_an_old_qr_code_no_longer_works(later: Callable[[timedelta], None]) -> None:
    handoff = Handoff()
    later(timedelta(minutes=5, seconds=1))
    assert handoff.status()["status"] == "expired"
    assert handoff.deliver().status_code == 404

    # 网页开着不关，每五分钟就换一张码；没人扫过的不留在库里。
    Handoff()
    assert handoff.stored() == (None, 0)


def test_ciphertext_is_deleted_after_72_hours(later: Callable[[timedelta], None]) -> None:
    handoff = Handoff()
    handoff.deliver()
    client.post(f"{handoff.url}/advice", json=sealed(), headers=handoff.desktop)

    later(timedelta(hours=71))
    Handoff()  # 建新的移交时顺便清理，没到期的不能动
    row, advice = handoff.stored()
    assert (bool(row.ciphertext), advice) == (True, 1)

    later(timedelta(hours=72, seconds=1))
    assert handoff.status()["status"] == "expired"
    assert client.get(f"{handoff.url}/advice", headers=handoff.phone).status_code == 404
    Handoff()
    row, advice = handoff.stored()
    assert (row.phone_key, row.nonce, row.ciphertext, advice) == (None, None, None, 0)

    later(timedelta(hours=72) + handoffs.SHELL_TIME + timedelta(seconds=1))
    Handoff()
    assert handoff.stored() == (None, 0)


def test_expired_ciphertext_is_deleted_even_if_nobody_asks(
    later: Callable[[timedelta], None],
) -> None:
    handoff = Handoff()
    handoff.deliver()
    later(timedelta(hours=73))
    with TestClient(app):  # 服务启动后自己会清理
        deadline = time.monotonic() + 5
        while handoff.stored()[0].ciphertext and time.monotonic() < deadline:
            time.sleep(0.02)
    assert handoff.stored()[0].ciphertext is None


@pytest.mark.parametrize("side", ["desktop", "phone"])
def test_either_side_can_end_it(side: str) -> None:
    handoff = Handoff()
    handoff.deliver()
    client.post(f"{handoff.url}/advice", json=sealed(), headers=handoff.desktop)

    ended = client.delete(handoff.url, headers=getattr(handoff, side))
    assert (ended.status_code, ended.content) == (204, b"")
    row, advice = handoff.stored()
    assert (row.phone_key, row.nonce, row.ciphertext, advice) == (None, None, None, 0)

    # 另一方晚一步来结束，也要得到成功的答复；手机要靠它删掉自己的存根。
    for headers in (handoff.desktop, handoff.phone):
        assert client.delete(handoff.url, headers=headers).status_code == 204
    assert handoff.status()["status"] == "expired"
    late = client.post(f"{handoff.url}/advice", json=sealed(), headers=handoff.desktop)
    assert late.status_code == 404
    assert handoff.deliver().status_code == 404


def test_ending_also_deletes_advice_that_is_still_being_sent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handoff = Handoff()
    handoff.deliver()
    count = handoffs._count_advice
    ending = threading.Thread(
        target=client.delete, args=[handoff.url], kwargs={"headers": handoff.phone}
    )

    def end_meanwhile(*args: object) -> int:
        ending.start()
        ending.join(timeout=0.5)  # 结束的一方要等这一条送完，所以半秒到了还没办成
        return count(*args)

    monkeypatch.setattr(handoffs, "_count_advice", end_meanwhile)
    client.post(f"{handoff.url}/advice", json=sealed(), headers=handoff.desktop)
    ending.join()
    assert handoff.stored()[1] == 0


# ---- 令牌 ----


def test_wrong_token_and_unknown_session_get_the_same_answer() -> None:
    handoff = Handoff()
    handoff.deliver()
    unknown = "/pocket/handoffs/not-a-real-session-0001"
    answers = [
        client.get(unknown, headers=handoff.desktop),
        client.get(handoff.url),
        client.get(handoff.url, headers=handoff.phone),
        client.get(handoff.url, headers=bearer("wrong")),
        client.post(f"{handoff.url}/advice", json=sealed(), headers=handoff.phone),
        client.get(f"{handoff.url}/advice", headers=handoff.desktop),
        client.delete(handoff.url, headers=bearer("wrong")),
        client.delete(unknown, headers=handoff.phone),
        client.put(f"{unknown}/case", json={"phone_key": phone_key(), "sealed": sealed()}),
    ]
    assert {answer.status_code for answer in answers} == {404}
    assert len({answer.text for answer in answers}) == 1


@pytest.mark.parametrize("session", ["%00" * 16, "short", "x" * 65, "%E4%B8%AD" * 16])
def test_a_malformed_session_is_just_unknown(session: str) -> None:
    url = f"/pocket/handoffs/{session}"
    delivery = {"phone_key": phone_key(), "sealed": sealed()}
    anyone = bearer("anything")
    answers = [
        client.get(url, headers=anyone),
        client.put(f"{url}/case", json=delivery),
        client.post(f"{url}/advice", json=sealed(), headers=anyone),
        client.get(f"{url}/advice", headers=anyone),
        client.delete(url, headers=anyone),
    ]
    assert {answer.status_code for answer in answers} == {404}
    assert len({answer.text for answer in answers}) == 1


def test_missing_phone_token_does_not_match_an_empty_one() -> None:
    """手机还没交材料时没有手机令牌，这时不能让「没有令牌」蒙混过去。"""
    handoff = Handoff()
    for headers in ({}, bearer("")):
        assert client.get(f"{handoff.url}/advice", headers=headers).status_code == 404
        assert client.delete(handoff.url, headers=headers).status_code == 404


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


# ---- 大小和格式 ----


def test_size_limits() -> None:
    handoff = Handoff()
    assert handoff.deliver(sealed=sealed(handoffs.MAX_CASE_BYTES + 1)).status_code == 413
    # 超了的那次不算数，减掉一些还能再交。
    assert handoff.deliver(sealed=sealed(handoffs.MAX_CASE_BYTES)).status_code == 200

    def advise(size: int):
        return client.post(f"{handoff.url}/advice", json=sealed(size), headers=handoff.desktop)

    assert advise(handoffs.MAX_ADVICE_BYTES + 1).status_code == 413
    assert advise(handoffs.MAX_ADVICE_BYTES).status_code == 201
    for _ in range(handoffs.MAX_ADVICE_COUNT - 1):
        assert advise(64).status_code == 201
    assert advise(64).status_code == 413


def test_an_oversized_body_is_refused_while_reading() -> None:
    url = f"{Handoff().url}/case"
    refused = client.put(url, content=b"x" * (MAX_BODY_BYTES + 1))
    assert refused.status_code == 413
    assert isinstance(refused.json()["detail"], str)


@pytest.mark.parametrize(
    "changes",
    [
        {"phone_key": None},
        {"phone_key": "不是公钥"},
        {"phone_key": phone_key(PublicFormat.CompressedPoint)},
        {"phone_key": b64(b"\x04" + os.urandom(64))},  # 长度对，但不在曲线上
        {"sealed": {"nonce": b64(os.urandom(11)), "ciphertext": b64(os.urandom(64))}},
        {"sealed": {"nonce": b64(os.urandom(12)), "ciphertext": b64(os.urandom(16))}},
        # 标准 base64 的写法手机解不开，收下了就会一直卡在这一条。
        {"sealed": {"nonce": b64(os.urandom(12)), "ciphertext": "+/" * 32}},
        {"sealed": {"nonce": b64(os.urandom(12)), "ciphertext": "A" * 33}},
        {"sealed": "密文"},
    ],
)
def test_malformed_deliveries_are_refused(changes: dict[str, object]) -> None:
    handoff = Handoff()
    refused = handoff.deliver(**changes)
    assert refused.status_code == 422
    assert refused.json() == {"detail": "发来的内容格式不对，请更新应用后再试。"}
    assert handoff.deliver().status_code == 200


def test_broken_json_is_refused_in_one_sentence() -> None:
    refused = client.put(f"{Handoff().url}/case", content=b"{")
    assert (refused.status_code, type(refused.json()["detail"])) == (422, str)


# ---- 访问口令 ----


@pytest.mark.parametrize("prefix", ["", "/api"])
def test_only_opening_a_handoff_needs_the_workspace_password(
    prefix: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """应用直接运行，和整个挂在 /api 下运行，都是同样的规矩。"""
    monkeypatch.setenv("LEXFLOW_ACCESS_TOKEN", "deployment-secret")
    pocket = f"{prefix}/pocket"
    caller = TestClient(mounted.app if prefix else app)
    assert caller.post(f"{pocket}/handoffs").status_code == 401
    assert caller.get(f"{prefix}/cases/overview").status_code == 401

    opened = caller.post(
        f"{pocket}/handoffs", headers={"X-LexFlow-Access": "deployment-secret"}
    ).json()
    url = f"{pocket}/handoffs/{opened['session']}"
    delivered = caller.put(f"{url}/case", json={"phone_key": phone_key(), "sealed": sealed()})
    assert delivered.status_code == 200
    phone = bearer(delivered.json()["phone_token"])
    assert caller.get(url, headers=bearer(opened["desktop_token"])).status_code == 200
    assert caller.get(f"{url}/advice", headers=phone).status_code == 200
    assert caller.delete(url, headers=phone).status_code == 204
    assert caller.get(f"{pocket}/knowledge").status_code == 200
    blank = caller.post(f"{pocket}/assist/polish", json={"text": " ", "tone": "firm"})
    assert blank.status_code == 422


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
