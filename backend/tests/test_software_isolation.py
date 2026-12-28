import base64
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import pytest
from test_software_comparison import URL
from test_software_comparison import client_db as client_db

from app.api.software_tools import router
from app.services.software_p7 import isolation, logic, native

SOURCE = b'def amount(x,y):\n a=x+12\n b=discount("valid",a)\n return b*5+y//4-a+x*3\n'
MASK = SOURCE.replace(b"12", b"(3*4)").replace(b'"valid"', rb'("va"+"l\u0069d")')
FILES = {"left": ("a.py", SOURCE), "right": ("b.py", MASK)}


def test_fold_and_exclusions():
    inputs = list(FILES.values())
    result = logic.analyze(inputs, True)["expression"]
    assert result["version"] == "ranges-v3" and result["pairs"]
    assert result["sides"][1]["arithmetic"] == result["sides"][1]["strings"] == 1
    assert not logic.analyze([*inputs, inputs[0]], True)["expression"]["pairs"]
    for changed in (b"(3*5)", b"(x*4)", b"(2147483647+1)", b"call(12)"):
        assert not logic.analyze([inputs[0], ("b.py", MASK.replace(b"(3*4)", changed))], True)[
            "expression"
        ]["pairs"]
    assert not logic.analyze(inputs, True, range_version="ranges-v2")["expression"]["pairs"]


def test_dispatch_clue():
    source = (
        b"function f(n){while(n){switch(n){case 1:return 1; case 2:return 0; case 3:return 2;}}}"
    )
    result = logic.analyze([("a.js", source)] * 2, True)["expression"]
    assert result["sides"][0]["dispatch"] == 1


def test_spread():
    assert native.spread(list(range(101)), 3) == [0, 50, 100]
    assert native.spread([1, 2], 12) == [1, 2]
    assert "error" in native.compare([("oversize", b"x" * (native.MAX_SIZE + 1))])


def test_isolated_only_and_missing_worker(client_db, monkeypatch):
    client, _ = client_db
    client.app.include_router(router)
    monkeypatch.setenv("LEXFLOW_SOFTWARE_ISOLATED_ONLY", "1")
    monkeypatch.setattr(isolation.shutil, "which", lambda _: None)
    assert client.post(URL, files=FILES).status_code == 403
    assert client.post(URL + "/tools/binary", files=FILES).status_code == 403
    response = client.post(URL + "/tools/isolated", files=FILES, data={"mode": "source"})
    assert response.status_code == 503 and "未回退" in response.text
    assert (
        client.post(URL + "/tools/isolated", files=FILES, data={"mode": "unknown"}).status_code
        == 422
    )


def test_worker_protocol():
    command = isolation.command("docker", "job")
    assert {
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--user=65534:65534",
        "--pull=never",
        "--memory=2g",
        "--cpus=2",
    } <= set(command)
    assert "--mount" not in command and "-v" not in command
    payload = {
        "mode": "source",
        "files": [[n, base64.b64encode(d).decode()] for n, d in FILES.values()],
    }
    output = subprocess.check_output(
        [sys.executable, "-I", "-B", str(Path(isolation.__file__))],
        input=json.dumps(payload).encode(),
        timeout=15,
    )
    report = json.loads(output)
    assert report["hashes"] == [sha256(data).hexdigest() for _, data in FILES.values()]
    assert report["expression"]["pairs"]


@pytest.mark.skipif(not isolation.shutil.which("docker"), reason="Docker not installed")
def test_live_isolated_container():
    if subprocess.run(
        ["docker", "image", "inspect", "lexflow-review:1"],
        capture_output=True,
        timeout=10,
    ).returncode:
        pytest.skip("Build the isolated worker image first")
    assert isolation.run(list(FILES.values()), "source")["expression"]["pairs"]
