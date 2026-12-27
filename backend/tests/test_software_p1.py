import random
import struct
import sys
from pathlib import Path

import pytest
from test_software_comparison import FILES, URL
from test_software_comparison import client_db as client_db

from app import models
from app.api.software_tools import router
from app.services.software_p1 import binary

TOOLS = URL + "/tools/"


def elf():
    data = bytearray(128)
    data[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<H", data, 18, 62)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, 1)
    struct.pack_into("<IIQ", data, 64, 1, 5, 128)
    struct.pack_into("<Q", data, 96, 256)
    return bytes(data) + bytes(range(256))


def test_binary_elf_and_bad_files(client_db):
    client, _ = client_db
    client.app.include_router(router)
    data = elf()
    args = {"left": ("a", data), "right": ("b", data[:-1] + b"0")}
    result = client.post(TOOLS + "binary", files=args).json()
    assert result["shared"] == 3 and result["similarity"] == 0.6 and not result["identical"]
    for invalid in (b"MZ", b"bad", data[:200], b"\x7fELF"):
        args["left"] = ("a", invalid)
        assert client.post(TOOLS + "binary", files=args).status_code == 422


@pytest.mark.skipif(sys.platform != "win32", reason="uses installed Windows Python executable")
def test_real_pe():
    data = Path(sys.executable).read_bytes()
    result = binary.compare(("a.exe", data), ("b.exe", data))
    assert result["similarity"] == 1 and result["identical_regions"]
    assert binary.compare(("a.exe", data), ("b", elf()))["similarity"] is None


def dataset():
    return (
        "project,pair,split,score,label\n"
        + "".join(
            f"{split},{split}{i},{split},{0.8 if i % 2 else 0.2},{i % 2}\n"
            for split in ("train", "test")
            for i in range(20)
        )
    ).encode()


def test_validation_only(client_db):
    client, _ = client_db
    client.app.include_router(router)
    data = dataset().replace(b"test,test0,test,0.2", b"test,test0,test,0.9")
    result = client.post(TOOLS + "calibration", files={"samples": ("a.csv", data)}).json()
    assert (
        result["threshold"] == 0.8
        and result["validation"]["fp"] == 1
        and result["validation"]["recall"] == 1
    )
    assert result["validation"]["precision_interval"][0] < 10 / 11
    for invalid in [
        data.replace(b"test,test0", b"train,test0"),
        data.replace(b"0.8", b"nan"),
        data[:120],
        b"invalid",
    ]:
        assert (
            client.post(TOOLS + "calibration", files={"samples": ("a.csv", invalid)}).status_code
            == 422
        )


def test_history_scope_refresh_and_tampering(client_db):
    client, db = client_db
    client.app.include_router(router)
    db.add(models.Case(title="B", claimant="A", employer="B"))
    db.commit()
    original = client.post(URL, files=FILES, data={"case_id": 1}).json()["artifact_id"]
    model = models.EvidenceArtifact
    row = db.get(model, original)
    for _ in range(105):
        db.add(
            model(
                case_id=2,
                artifact_type="comparison",
                engine=row.engine,
                status="pending_review",
                created_by=row.created_by,
                derived_sha256=row.derived_sha256,
                source_sha256=row.source_sha256,
                payload=row.payload,
                title="测试",
            )
        )
    db.commit()

    def run(ids):
        return client.post(TOOLS + "history", data={"case_ids": ids}, files={"left": FILES["left"]})

    assert run([1, 2]).json()["scanned"] == 106
    result = run([1]).json()
    assert (
        result["rebuilt"] == 0
        and result["matches"][0]["exact"]
        and {r["case_id"] for r in result["matches"]} == {1}
    )
    saved = row.payload
    row.payload = "{}"
    db.commit()
    assert run([1]).json()["invalid"] == 1 and not run([1]).json()["matches"]
    row.payload = saved
    db.add(models.EvidenceReview(artifact_id=original, decision="rejected"))
    db.commit()
    assert run([1]).json()["scanned"] == 0
    assert run([1, 999]).status_code == 404


def test_content_windows_survive_shift():
    data = random.Random(42).randbytes(16384)
    first = set(binary.anchors(data))
    assert len(first) > 25 and first == set(binary.anchors(b"\x00" + data))
