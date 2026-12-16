from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from app.api.software_tools import router
from app.services.software_p7 import bytecode, logic
from test_software_comparison import client_db as client_db, URL
from test_software_p2 import unpack, verify

SOURCE = b"""def calculate(price,rate):
    subtotal = price * rate + 5
    discount = subtotal - rate * 3
    fee = discount * 13 + rate
    return fee + price // 4
"""
MASKED = b"\n" + SOURCE.replace(b"subtotal", b"_0xaaaa").replace(b"13", b"0xd")
FILES = {"left": ("fees.py", SOURCE), "right": ("other.py", MASKED)}


def test_ranges_and_rules():
    inputs = list(FILES.values())
    ranges = logic.analyze(inputs, True)["expression"]
    assert ranges["total"] == 1
    pair = ranges["pairs"][0]
    assert pair["left"] == ["fees.py", 2] and pair["right"] == ["other.py", 3]
    assert (
        pair["ends"] == [5, 6]
        and ranges["sides"][1]["hex"] == 1
        and ranges["sides"][1]["masked"] == 2
    )
    upstream = logic.analyze([*inputs, inputs[0]], True)["expression"]
    assert upstream["filters"]["upstream"] == ranges["shared"] and not upstream["pairs"]
    repeated = logic.analyze([("all.py", SOURCE * 2), inputs[1]], True)["expression"]
    assert repeated["filters"]["repeated"] and not repeated["pairs"]
    altered = logic.analyze(
        [inputs[0], ("other.py", MASKED.replace(b"0xd", b"0xe"))], True
    )["expression"]
    assert not altered["pairs"]
    short = logic.analyze([("a.py", b"def f(x): return x+1")] * 2, True)["expression"]
    assert short["partial"] and short["sides"][0]["short"] == 1
    assert "expression" not in logic.analyze(inputs)


def test_expression_replay_and_archive(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(router)
    result = client.post(
        URL, files=FILES, data={"case_id": 1, "professional": True}
    ).json()
    report = result["report"]
    assert result["explanation"]["cards"][-1]["id"] == "S24"
    assert result["preview"][-1]["right"][2][0] == 3
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    unpack(client, report, tmp_path)
    parser = bytecode.JAR.parents[1] / "software-parsers/tree_sitter_python"
    if parser.is_dir():
        shutil.copytree(parser, tmp_path / "software-parsers/tree_sitter_python")
    replay = verify(tmp_path, FILES, report["sha256"])
    assert replay.returncode == 0, replay.stdout


def test_invalid_class(client_db):
    client, _ = client_db
    client.app.include_router(router)
    response = client.post(
        URL + "/tools/binary",
        files={side: ("fake.class", b"invalid") for side in FILES},
    )
    assert response.status_code == 422


@pytest.mark.skipif(
    not bytecode.JAR.is_file() or not shutil.which("javac"),
    reason="CFR and JDK required",
)
def test_class_pair(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(router)
    files = {}
    for side, name in [("left", "Fee"), ("right", "Estimate")]:
        unit = tmp_path / (name + ".java")
        unit.write_text(
            "public class "
            + name
            + " {public int sum(int a,int b){int weight=a*19-b; int fee=weight*8+18; return fee/3+a*2-b;}}"
        )
        subprocess.run(["javac", "-g:none", str(unit)], check=True, timeout=20)
        files[side] = (name + ".class", unit.with_suffix(".class").read_bytes())
    response = client.post(URL + "/tools/binary", files=files).json()
    assert (
        response["bytecode"]["matched"] == 1
        and response["bytecode"]["expression"]["total"] == 1
    )
    assert response["preview"][0]["left"]


@pytest.mark.skipif(
    sys.platform != "win32"
    or not (bytecode.JAR.parents[1] / "software-native/angr").is_dir(),
    reason="Windows native analysis required",
)
def test_native_release(client_db):
    client, _ = client_db
    client.app.include_router(router)
    data = Path(sys.executable).read_bytes()
    response = client.post(
        URL + "/tools/binary",
        files={side: ("release.exe", data) for side in FILES},
        data={"decompile": True},
    )
    result = response.json()["native"]
    assert result["pairs"] and result["sides"][0]["attempted"] <= 12
