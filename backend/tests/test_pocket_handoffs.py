"""移交接口：密文原样转交，只收一次，到期或结束就真的删掉。"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.clock import utc_now
from app.main import app
from app.services.pocket import handoffs
from tests.pocket_helpers import Handoff, client, phone_key, sealed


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


def test_a_lost_answer_can_be_asked_for_again() -> None:
    """应答丢在路上时，手机把同一份再交一次：换新令牌，旧的作废，还能亲手删掉。"""
    handoff = Handoff()
    body = {"phone_key": phone_key(), "sealed": sealed()}
    lost, again = (client.put(f"{handoff.url}/case", json=body) for _ in range(2))
    assert (lost.status_code, again.status_code) == (200, 200)
    old, new = (
        {"Authorization": f"Bearer {answer.json()['phone_token']}"} for answer in (lost, again)
    )
    assert client.get(f"{handoff.url}/advice", headers=old).status_code == 404
    assert client.get(f"{handoff.url}/advice", headers=new).json() == {"advice": []}
    assert client.delete(handoff.url, headers=new).status_code == 204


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
