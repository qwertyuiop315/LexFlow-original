"""移交里的原文件：只有密文，分段收发，限大小和份数，结束或到期就真的删掉。"""

from __future__ import annotations

import os
import threading
from datetime import timedelta

import pytest

from app.api import pocket
from app.clock import utc_now
from app.database import SessionLocal
from app.services import forensic_runs
from app.services.pocket import files, handoffs
from tests.pocket_helpers import Handoff, bearer, client

ANALYSED = {
    "summary": {"title": "说不准", "band": "uncertain", "median": 0.5},
    "model": {"name": "甲", "sha256": "0" * 64, "revision": "1"},
}


@pytest.fixture
def handoff() -> Handoff:
    delivered = Handoff()
    delivered.deliver()
    return delivered


def test_files_come_back_byte_for_byte(handoff: Handoff) -> None:
    """跨好几段的大文件和不满一段的小文件，取回来都要和传上去的一样。"""
    video, voice = os.urandom(files.PIECE_BYTES * 2 + 7), os.urandom(500)
    assert handoff.status()["files"] == []
    for material, content in (("video-1", video), ("voice-1", voice)):
        sent = handoff.send_file(material, content)
        assert (sent.status_code, sent.content) == (204, b"")

    assert handoff.status()["files"] == [
        {"id": "video-1", "bytes": len(video)},
        {"id": "voice-1", "bytes": len(voice)},
    ]
    taken = handoff.take_file("video-1")
    assert taken.content == video
    assert taken.headers["content-type"] == "application/octet-stream"
    assert taken.headers["cache-control"] == "no-store"
    assert handoff.take_file("voice-1").content == voice


def test_sending_the_same_file_again_replaces_it(handoff: Handoff) -> None:
    handoff.send_file("video-1", os.urandom(files.PIECE_BYTES * 3))
    again = os.urandom(2000)
    assert handoff.send_file("video-1", again).status_code == 204
    assert handoff.status()["files"] == [{"id": "video-1", "bytes": 2000}]
    assert handoff.take_file("video-1").content == again
    assert handoff.stored_pieces() == 1


# ---- 拒绝什么 ----


def test_only_the_phone_sends_and_only_the_desktop_takes(handoff: Handoff) -> None:
    handoff.send_file("video-1", os.urandom(500))
    other = Handoff()
    other.deliver()
    url = f"{handoff.url}/files/video-1"
    answers = [
        client.put(url, content=os.urandom(500)),
        *(
            client.put(url, content=os.urandom(500), headers=headers)
            for headers in (handoff.desktop, other.phone, bearer("wrong"))
        ),
        client.get(url),
        *(client.get(url, headers=headers) for headers in (handoff.phone, other.desktop)),
    ]
    assert {answer.status_code for answer in answers} == {404}
    assert len({answer.text for answer in answers}) == 1
    assert handoff.status()["files"] == [{"id": "video-1", "bytes": 500}]
    assert handoff.take_file("video-2").status_code == 404


def test_a_stranger_is_refused_before_anything_is_read(
    handoff: Handoff, monkeypatch: pytest.MonkeyPatch
) -> None:
    receiving = []
    monkeypatch.setattr(pocket, "SpooledTemporaryFile", lambda *args: receiving.append(args))
    url = f"{handoff.url}/files/video-1"
    refused = client.put(url, content=os.urandom(500), headers=bearer("wrong"))
    assert (refused.status_code, receiving) == (404, [])


def test_an_oversized_file_is_refused_and_nothing_is_kept(
    handoff: Handoff, monkeypatch: pytest.MonkeyPatch
) -> None:
    stored = []
    monkeypatch.setattr(files, "add", lambda *args: stored.append(args))
    refused = handoff.send_file("video-1", bytes(files.MAX_FILE_BYTES + 1))
    assert (refused.status_code, stored) == (413, [])
    assert "30 MB" in refused.json()["detail"]
    assert handoff.send_file("video-1", bytes(files.MAX_FILE_BYTES)).status_code == 204
    assert len(stored) == 1


def test_at_most_five_files(handoff: Handoff) -> None:
    for number in range(files.MAX_FILE_COUNT):
        assert handoff.send_file(f"photo-{number}", os.urandom(100)).status_code == 204
    assert handoff.send_file("photo-9", os.urandom(100)).status_code == 413
    # 已经收下的重传一次，不占新的名额。
    assert handoff.send_file("photo-0", os.urandom(100)).status_code == 204


@pytest.mark.parametrize("size", [0, 12, files.SEALING_BYTES])
def test_a_file_cut_short_is_refused(handoff: Handoff, size: int) -> None:
    refused = handoff.send_file("video-1", os.urandom(size))
    assert (refused.status_code, type(refused.json()["detail"])) == (422, str)
    assert handoff.stored_pieces() == 0


def test_a_malformed_material_is_refused(handoff: Handoff) -> None:
    for material in ("x" * 65, "%E8%A7%86%E9%A2%91", "a.b"):
        assert handoff.send_file(material, os.urandom(100)).status_code == 422


# ---- 到期和结束 ----


@pytest.fixture
def review(handoff: Handoff, monkeypatch: pytest.MonkeyPatch, tmp_path):
    """工作台复核过手机交来的原文件，检测记录和原文件都存在了服务器上。返回记录编号和它的目录。"""
    monkeypatch.setenv("LEXFLOW_LOCAL_VISION", "true")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(forensic_runs, "analyze_visual", lambda *_, **__: ANALYSED)
    answer = client.post(
        "/vision/forensics/runs",
        data={"kind": "image", "handoff": handoff.opened["session"]},
        files={"file": ("poster.jpg", b"original")},
    )
    assert answer.status_code == 201
    run = answer.json()["id"]
    return run, forensic_runs.run_dir(run)


@pytest.mark.parametrize("side", ["desktop", "phone"])
def test_ending_deletes_what_the_review_stored(handoff: Handoff, review, side: str) -> None:
    _, stored = review
    with SessionLocal() as db:
        handoffs.clear_expired(db)
    assert (stored / "original.media").read_bytes() == b"original", "移交还没结束，先留着"
    client.delete(handoff.url, headers=getattr(handoff, side))
    assert not stored.exists()


def test_a_review_archived_to_a_case_stays(handoff: Handoff, review) -> None:
    run, stored = review
    case = client.post("/cases", json={"title": "复核", "claimant": "甲", "employer": "乙"}).json()[
        "id"
    ]
    filed = client.post(
        f"/vision/forensics/runs/{run}/archive", json={"case_id": case, "purpose": "复核"}
    )
    assert filed.status_code == 201
    client.delete(handoff.url, headers=handoff.phone)
    assert (stored / "original.media").exists()


@pytest.mark.parametrize("side", ["desktop", "phone"])
def test_ending_deletes_the_files(handoff: Handoff, side: str) -> None:
    handoff.send_file("video-1", os.urandom(files.PIECE_BYTES + 1))
    assert handoff.stored_pieces() == 2
    assert client.delete(handoff.url, headers=getattr(handoff, side)).status_code == 204
    assert handoff.stored_pieces() == 0
    assert handoff.take_file("video-1").status_code == 404
    assert handoff.send_file("video-1", os.urandom(100)).status_code == 404


def test_files_are_deleted_after_72_hours(
    handoff: Handoff, monkeypatch: pytest.MonkeyPatch
) -> None:
    handoff.send_file("video-1", os.urandom(100))
    monkeypatch.setattr(handoffs, "utc_now", lambda: utc_now() + timedelta(hours=72, seconds=1))
    assert handoff.take_file("video-1").status_code == 404
    assert handoff.send_file("video-2", os.urandom(100)).status_code == 404
    Handoff()  # 建新的移交时顺便清理
    assert handoff.stored_pieces() == 0


def test_a_file_that_arrives_after_the_end_is_not_kept(
    handoff: Handoff, monkeypatch: pytest.MonkeyPatch
) -> None:
    """文件要传一会儿。传到一半对方结束了，传完的也不能留下。"""
    check = files.check

    def end_after_check(*args: object) -> None:
        check(*args)
        client.delete(handoff.url, headers=handoff.desktop)

    monkeypatch.setattr(files, "check", end_after_check)
    assert handoff.send_file("video-1", os.urandom(100)).status_code == 404
    assert handoff.stored_pieces() == 0


def test_ending_waits_for_a_file_that_is_being_stored(
    handoff: Handoff, monkeypatch: pytest.MonkeyPatch
) -> None:
    admit = files._admit
    ending = threading.Thread(
        target=client.delete, args=[handoff.url], kwargs={"headers": handoff.desktop}
    )

    def end_meanwhile(*args: object) -> None:
        admit(*args)
        if calls:  # 第一次是收之前的检查，第二次才是正在存
            ending.start()
            ending.join(timeout=0.5)
        calls.append(True)

    calls: list[bool] = []
    monkeypatch.setattr(files, "_admit", end_meanwhile)
    handoff.send_file("video-1", os.urandom(100))
    ending.join()
    assert handoff.stored_pieces() == 0
