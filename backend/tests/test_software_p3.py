import json
from pathlib import Path
import subprocess
import pytest
from app.services.software_p3 import correspondence as engine, attach
from app.services.software_comparison import report_digest
from app.api.software_tools import router
from test_software_comparison import client_db as client_db, URL, FILES, bundle
from test_software_p2 import unpack, verify, MODELS

ORIGINAL = b"def main(x):\n    cost = x * 17 + 3\n    tax = x * 24 - 9\n    return cost + tax\n"
PARTS = b"def first(y):\n    cost = y * 17 + 3\n    return cost\ndef second(y):\n    tax = y * 24 - 9\n    return tax\n"


def test_assignment_and_intervals():
    assert set(engine.assign([[96, 94, 12], [95, 34, 15], [18, 22, 93]])) == {
        (0, 1),
        (1, 0),
        (2, 2),
    }
    assert engine.assign([[0], [85], [82]]) == [(1, 0)]
    assert (
        engine.union_size([("a", 1, 9), ("a", 5, 8), ("a", 8, 11), ("b", 1, 7)]) == 16
    )


def test_repeated_occurrences_and_ambiguity():
    f = ORIGINAL + ORIGINAL.replace(b"main", b"next")
    result = engine.analyze([("a.py", f), ("b.py", f)])
    assert result["ambiguous"] == result["singles"] == 2
    assert {x["left"][1] for x in result["pairs"]} == {1, 5}
    assert all(x["points"] < 100 for x in result["pairs"])


def test_rename_move_and_upstream():
    renamed = ORIGINAL.replace(b"main", b"move").replace(b"cost", b"amount")
    snapshots = [
        ("a.zip", bundle({"a.py": ORIGINAL})),
        ("b.zip", bundle({"src/new.py": renamed})),
    ]
    data = engine.analyze(snapshots)
    assert data["pairs"][0]["names"] == ["main", "move"]
    assert data["pairs"][0]["right"] == ["src/new.py", 1]
    assert data["sides"][1]["coverage"] == 1
    result = engine.analyze(snapshots + [("base.py", ORIGINAL)])
    assert not result["pairs"] and result["sides"][0]["coverage"] is None
    assert result["sides"][1]["excluded"] == 1


@pytest.mark.parametrize(
    "a,b,field", [(ORIGINAL, PARTS, "splits"), (PARTS, ORIGINAL, "merges")]
)
def test_split_merge(a, b, field):
    data = engine.analyze([("a.py", a), ("b.py", b)])
    assert data[field] == 1 and data["links"] == 2
    assert all(0 < s["covered"] < s["total"] for s in data["sides"])
    assert [p["group"] for p in data["pairs"]] == [1, 1]
    assert not engine.analyze([("a.py", a), ("b.py", b), ("lib.py", PARTS)])["pairs"]


def test_partial_and_no_false_zero(monkeypatch):
    result = engine.analyze([("a.py", ORIGINAL), ("b.py", b"def broken(")])
    assert result["partial"] and result["sides"][0]["coverage"] is None
    monkeypatch.setattr(engine, "MAX_FUNCTIONS", 1)
    result = engine.analyze([("a.py", PARTS), ("b.py", PARTS)])
    assert result["partial"] and result["sides"][1]["omitted"] == 1
    assert result["sides"][0]["coverage"] is None


def test_timeout(monkeypatch):
    def fail(*args, **kwargs):
        raise subprocess.TimeoutExpired("p3", 30)

    monkeypatch.setattr(subprocess, "run", fail)
    report = {"metrics": {"remaining": 5}}
    attach(report, [("a.py", ORIGINAL), ("b.py", PARTS)])
    assert report["metrics"] == {"remaining": 5} and "error" in report["refactoring"]


def test_opt_in_archive_replay_tamper(client_db, tmp_path):
    client, _ = client_db
    client.app.include_router(router)
    old = client.post(URL, files=FILES).json()["report"]
    assert "refactoring" not in old
    response = client.post(
        URL, files=FILES, data={"refactoring": True, "case_id": 1}
    ).json()
    report = response["report"]
    assert old["metrics"] == report["metrics"] and report["sha256"] == report_digest(
        report
    )
    assert report["refactoring"]["singles"] == 1 and response["preview"][-1]["left"]
    assert [c["id"] for c in response["explanation"]["cards"]][-2:] == ["S15", "S16"]
    assert client.get(URL + "/cases/1").json()[0]["report"] == report
    unpack(client, report, tmp_path)
    result = verify(tmp_path, FILES, report["sha256"])
    assert result.returncode == 0, result.stdout
    report["refactoring"]["singles"] = 999
    report["sha256"] = report_digest(report)
    (tmp_path / "report.json").write_text(json.dumps(report), encoding="utf8")
    assert verify(tmp_path, FILES, report["sha256"]).returncode != 0


@pytest.mark.skipif(
    not (MODELS / "model_quantized.onnx").is_file(), reason="local model unavailable"
)
def test_late_function_and_expanded_model(client_db):
    client, _ = client_db
    prefix = b"".join(f"def f{i}(z): return z + {i}\n".encode() for i in range(48))
    files = {"left": ("a.py", prefix + ORIGINAL), "right": ("b.py", ORIGINAL)}
    report = client.post(
        URL, files=files, data={"refactoring": True, "semantic": True}
    ).json()["report"]
    assert report["refactoring"]["pairs"][0]["left"] == ["a.py", 49]
    assert report["semantic"]["coverage"][0]["encoded"] == 49
    assert report["semantic"]["pairs"][0]["left"] == ["a.py", 49]


def test_realworld_fixed_inputs():
    """Use the pinned Java files locally. Never fetch or execute them in CI."""
    import os
    from hashlib import sha256

    if not os.getenv("LEXFLOW_REALWORLD"):
        pytest.skip(
            "set LEXFLOW_REALWORLD to the pinned checkout or flat sample directory"
        )
    root = Path(os.environ["LEXFLOW_REALWORLD"])
    manifest = json.loads(
        Path(__file__).with_name("realworld_p3.json").read_text("utf8")
    )
    samples = {}
    for path, h in manifest["files"].items():
        name = path.split("/")[1] + ".java"
        source = root / path if (root / path).is_file() else root / name
        data = source.read_bytes()
        assert sha256(data).hexdigest() == h
        samples[name] = (name, data)
    left = samples.pop("java-springboot-layered.java")
    expected = {
        "java-springboot-vertical.java": (7, 2783, 2837),
        "java-quarkus-vertical.java": (1, 133, 133),
        "java-springboot-hexagonal.java": (2, 391, 382),
    }
    for name, right in samples.items():
        result = engine.analyze([left, right])
        assert not result["partial"]
        assert (
            result["singles"],
            *[s["covered"] for s in result["sides"]],
        ) == expected[name]
        assert any(p["names"] == ["toSlug", "toSlug"] for p in result["pairs"])


def test_many_duplicate_candidates_are_not_negative_evidence():
    data = engine.analyze([("a.py", ORIGINAL), ("b.py", ORIGINAL * 34)])
    assert data["partial"] and data["pruned"] > 0
    assert data["sides"][0]["coverage"] is None


def test_one_to_one_display_limit_is_not_measurement_limit():
    source = b"".join(
        f"def m{i}(x): return x * {i} + {i + 5}\n".encode() for i in range(40)
    )
    data = engine.analyze([("a.py", source), ("b.py", source)])
    assert data["singles"] == 40 and len(data["pairs"]) == 32
    assert data["sides"][0]["coverage"] == 1
