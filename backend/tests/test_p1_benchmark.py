"""Check the frozen line oracle and the evidence verifier independently."""

import json
import sys
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

import pytest

from scripts import benchmark_p1_attribution as benchmark


def test_frozen_input_and_ground_truth():
    rows = benchmark.examples()
    assert benchmark.freeze(rows) == benchmark.FROZEN
    assert len(rows) == len({r.id for r in rows}) == 156
    signatures = set()
    for row in rows:
        a, b, upstream = row.sources
        signatures.add(tuple(sorted((tuple(sorted(a.items())), tuple(sorted(b.items()))))))
        for files, labels in zip((a, b), row.labels, strict=True):
            assert set(labels) == {
                (path, i)
                for path, data in files.items()
                if path != "package.json"
                for i in range(1, len(data.splitlines()) + 1)
            }
            for (path, i), (tag, src, n) in labels.items():
                assert tag in {"public", "own", "hold"}
                if tag == "public":
                    assert (
                        files[path].decode("utf-8-sig").splitlines()[i - 1].rstrip()
                        == upstream[src].decode().splitlines()[n - 1]
                    )
    assert len(signatures) == len(rows)


def test_label_change_cannot_pass_freeze():
    rows = benchmark.examples()
    rows[0].labels[0]["warehouse/calc.js", 1] = ("own", "", 0)
    assert benchmark.freeze(rows) != benchmark.FROZEN


def test_ground_truth_independent_of_detection():
    row = benchmark.example("thermal", "ts", "short_copy")
    counts, audit = benchmark.evaluate(row, {"partial": False, "regions": []})
    for side in ("A", "B"):
        assert counts[f"{side}_own"] == 1
        assert counts[f"{side}_expected"] == 8
    assert len(audit) == 2 and all(len(m["positions"]) == 8 for m in audit)


@pytest.fixture
def intact():
    row = benchmark.example("warehouse", "py", "copy")

    def locate(files):
        path, data = next(iter(files.items()))
        return {
            "path": path,
            "start": 1,
            "end": 9,
            "sha256": sha256(data).hexdigest(),
            "excerpt_sha256": sha256(data).hexdigest(),
        }

    a, b, u = map(locate, row.sources)
    region = {
        "left": a,
        "right": b,
        "sources": [u],
        "source_count": 1,
        "lines": 9,
        "eligible": True,
    }
    return row, region


def test_verified_deductions(intact):
    row, region = intact
    counts, log = benchmark.evaluate(row, {"partial": False, "regions": [region]})
    assert not log and counts["verified"] == counts["deductions"] == 1
    assert counts["A_correct"] == counts["B_correct"] == 9


@pytest.mark.parametrize("side", ["left", "right", "upstream"])
@pytest.mark.parametrize(
    "field,value",
    [
        ("path", "notthere.py"),
        ("start", 0),
        ("end", 8),
        ("sha256", "d" * 64),
        ("excerpt_sha256", "f" * 64),
    ],
)
def test_tampered_location(intact, side, field, value):
    row, region = intact
    where = region[side] if side != "upstream" else region["sources"][0]
    where[field] = value
    counts, log = benchmark.evaluate(row, {"partial": False, "regions": [region]})
    assert counts["invalid_regions"] == 1 and counts["verified"] == 0 and log


def test_correct_digests_do_not_prove_matching_contents(intact):
    row, region = intact
    a, b, u = row.sources
    src = region["sources"][0]
    data = u[src["path"]].replace(b"incoming", b"outgoing")
    row = replace(row, sources=(a, b, {src["path"]: data}))
    src["sha256"] = src["excerpt_sha256"] = sha256(data).hexdigest()
    counts, log = benchmark.evaluate(row, {"partial": False, "regions": [region]})
    assert counts["invalid_regions"] == 1 and log[0]["error"] == "contents"


def test_double_counting_interval_is_recorded(intact):
    row, region = intact
    counts, _ = benchmark.evaluate(row, {"partial": False, "regions": [region, region]})
    assert counts["overlap"] == 18
    assert counts["A_deducted"] == counts["B_deducted"] == 9


def test_false_deduction_of_private_expression(intact):
    row, region = intact
    row.labels[0]["warehouse/calc.py", 1] = ("own", "", 0)
    counts, log = benchmark.evaluate(row, {"partial": False, "regions": [region]})
    assert log[0]["error"] == "false" and log[0]["positions"] == [("warehouse/calc.py", 1)]
    assert counts["A_own_lost"] == 1 and counts["B_own_lost"] == 0


def test_deterministic_release_report():
    report = benchmark.run()
    assert report == benchmark.run()
    assert all(report["checks"].values())
    assert set(report["by_language"]) == {"js", "ts", "py"}
    assert all(bucket["cases"] == 12 for bucket in report["by_scenario"].values())
    for side in ("A", "B"):
        data = report["overall"][side]
        assert data["public"] == 936
        assert data["recall"] >= 0.95 and data["precision"] == 1
        assert data["own_lost"] == 0
        misses = sum(
            len(item["positions"])
            for row in report["audit"]
            for item in row["audit"]
            if item.get("side") == side and item["error"] == "missed"
        )
        assert misses == data["public"] - data["correct"]


def test_cli_persists_failed_report_before_nonzero_exit(monkeypatch):
    result = {"overall": {}, "checks": {"precise": False}, "audit": [{"case": "example"}]}
    writes = []
    monkeypatch.setattr(sys, "argv", ["benchmark", "--output", "benchmark.json", "--check"])
    monkeypatch.setattr(benchmark, "run", lambda: result)
    monkeypatch.setattr(
        Path, "write_text", lambda path, data, **kwargs: writes.append((path, json.loads(data)))
    )
    with pytest.raises(SystemExit) as raised:
        benchmark.main()
    assert raised.value.code == 1
    assert writes == [(Path("benchmark.json"), result)]
