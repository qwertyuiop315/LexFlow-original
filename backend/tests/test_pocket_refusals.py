"""移交接口拒绝什么：令牌不对、太大、格式不对、没有访问口令。报错都是一句人话。"""

from __future__ import annotations

import os

import pytest
from cryptography.hazmat.primitives.serialization import PublicFormat
from fastapi.testclient import TestClient

import main as mounted
from app.api.pocket import MAX_BODY_BYTES
from app.main import app
from app.services.pocket import handoffs
from tests.pocket_helpers import Handoff, b64, bearer, client, phone_key, sealed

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
