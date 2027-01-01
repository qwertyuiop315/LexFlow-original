"""Regression tests for the independent P2 labels, accounting and disk runner."""

import json
import sys
from pathlib import Path

import pytest

from scripts import benchmark_p2_repository as bench


def descriptor(location):
    return dict(zip(("batch", "path", "name", "start", "end"), location, strict=True))


def snippet(corpus, side, loc):
    batch, path, name, start, end = loc
    lines = corpus.batches[side, batch][path].splitlines()
    assert 1 <= start <= end <= len(lines)
    assert name.encode() in lines[start - 1]
    return lines[start - 1 : end]


def test_frozen_standard_inputs():
    corpus = bench.build()
    info = bench.inventory(corpus)
    assert info["sha256"] == "63cb2c05d989dd83f269413a8fd7783e02acc329653ab7d65cb100667e66c8c4"
    assert info["batches"] == 54 and info["labeled_queries"] == 81
    assert len({t.left for t in corpus.targets}) == len(corpus.targets)
    assert len({t.right for t in corpus.targets}) == len(corpus.targets)
    assert {t.variant for t in corpus.targets} == {"copy", "rename", "logging", "constant", "mixed"}
    for target in corpus.targets:
        a = snippet(corpus, "A", target.left)
        b = snippet(corpus, "B", target.right)
        assert (a == b) == (target.variant == "copy")
        assert (target.left[2] != target.right[2]) == (target.variant in {"rename", "mixed"})
        assert (len(a) + 1 == len(b)) == (target.variant in {"logging", "mixed"})
        if target.left[0] == "01":
            assert target.right[0] == "27" and a == b


def test_incremental_mutations_and_renamed_labels():
    base = bench.build(blocks=9)
    revised, changes = bench.update(base)
    assert not changes["A", "12"] and not changes["B", "03"]
    assert ("A", "12") not in revised.batches and ("B", "03") not in revised.batches
    assert (
        changes["B", "10"]["moved/index.py"] == base.batches["B", "10"]["archive/shelf10/module.py"]
    )
    assert "archive/shelf10/module.py" not in changes["B", "10"]
    path = "src/area2/compute.js"
    assert changes["A", "02"][path] != base.batches["A", "02"][path]
    assert len(revised.targets) == 75 * 9
    assert sum(t.variant == "edited" for t in revised.targets) == 1
    for target in revised.targets:
        snippet(revised, "A", target.left)
        snippet(revised, "B", target.right)
    sentinels = bench.evaluate(revised.targets, [])["batch_01_to_27"]
    assert len(sentinels) == 3


@pytest.mark.parametrize("percent", [0, 100])
def test_pressure_preview_without_running_index(percent):
    corpus = bench.build(scale=True, blocks=2, exact_percent=percent)
    assert sum(t.variant == "copy" for t in corpus.targets) == (3 if percent == 0 else 162)
    rows = [data for files in corpus.batches.values() for data in files.values()]
    assert all(0 < len(blob) <= 512 * 1024 for blob in rows)
    lines = [line.strip() for data in rows for line in data.splitlines()]
    assert all(line and not line.startswith((b"#", b"//")) for line in lines)
    assert len(lines) > 87000 and len(set(lines)) > 10000


@pytest.mark.parametrize("rank", [1, 4, 10, 11, None])
def test_score_does_not_confuse_candidates_with_verification(rank):
    target = bench.build().targets[0]
    correct = descriptor(target.right)
    decoys = [{"right": {**correct, "name": f"near_{n}"}, "verification": None} for n in range(10)]
    if rank:
        decoys.insert(rank - 1, {"right": correct, "verification": None})
    result = bench.evaluate([target], [{"left": descriptor(target.left), "candidates": decoys}])
    overall = result["overall"]
    assert overall["top1"] == int(rank == 1)
    assert overall["top10"] == int(rank is not None and rank <= 10)
    assert not overall["with_ranges"] and not overall["absent"]


def test_empty_result_is_not_success_and_missing_is_distinct():
    first, second, *_ = bench.build().targets
    result = bench.evaluate([first, second], [{"left": descriptor(first.left), "candidates": []}])
    assert result["overall"]["absent"] == 1 and result["overall"]["empty"] == 1
    assert result["overall"]["recall_at_10"] == 0 and len(result["missed"]) == 2
    assert result["unmatched_probe_candidates"] is None


def test_interval_or_path_changes_are_visible_even_if_name_matches():
    target = bench.build().targets[0]
    proof = {"method": "synthetic", "ranges": [{"left": [2, 4], "right": [12, 14]}]}
    hit = {"right": descriptor(target.right), "verification": proof}
    results = [{"left": descriptor(target.left), "candidates": [hit]}]
    before = bench.signatures(results)
    assert bench.evaluate([target], results)["out_of_bounds_ranges"] == 1
    proof["ranges"][0]["right"][1] += 1
    after = bench.signatures(results)
    diff = bench.differences(before, after)
    assert diff["candidates"]["difference"] == 0 and diff["intervals"]["difference"] == 2
    hit["right"]["path"] = "another/path.c"
    assert bench.differences(after, bench.signatures(results))["candidates"]["difference"] == 2
    assert bench.evaluate([target], results)["overall"]["top10"] == 0


def test_default_cli_reports_failed_checks_before_exit(monkeypatch):
    output = []
    args = []

    def run(**opts):
        args.append(opts)
        return {"checks": {"sentinels": False}, "phases": {}}

    monkeypatch.setattr(
        sys, "argv", ["bench", "--scale", "--blocks", "2", "--output", "bench.json", "--check"]
    )
    monkeypatch.setattr(bench, "run", run)
    monkeypatch.setattr(
        Path, "write_text", lambda path, data, **kwargs: output.append((path, json.loads(data)))
    )
    with pytest.raises(SystemExit) as exit_status:
        bench.main()
    assert exit_status.value.code == 1
    assert args == [{"scale": True, "blocks": 2, "exact_percent": None}]
    assert output == [(Path("bench.json"), {"checks": {"sentinels": False}, "phases": {}})]


def test_small_real_disk_repository(tmp_path):
    for lang in ["tree_sitter", "tree_sitter_python"]:
        pytest.importorskip(lang)
    from app.services.repository_index import store

    original = bench.build()
    subset = bench.Corpus(
        batches={
            k: {path: data for path, data in files.items() if path.endswith(".py")}
            for k, files in original.batches.items()
            if k in {("A", "01"), ("B", "27")}
        },
        targets=[t for t in original.targets if t.lang == "py" and t.left[0] == "01"],
    )
    idx = store.Repository(tmp_path, 1, "b" * 32)
    report, signature = bench.phase(idx, tmp_path, subset, subset.batches)
    assert report["disk_bytes"] > 0 and report["peak_rss_bytes"] > 0
    assert report["retrieval"]["overall"]["top10"] == 1
    assert signature[0] and signature[1]
