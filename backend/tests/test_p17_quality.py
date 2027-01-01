"""Synthetic controls for stable scheduling, signed audit and offline margin mining."""

import json
from argparse import Namespace
from copy import deepcopy

import pytest

from app.services import p17_quality as policy
from scripts import p14_feedback as cli
from scripts import p17_quality as analysis


def sample():
    return cli.demo_data()["rows"][2:]


def test_interleaves_training_without_changing_pairs_or_splits():
    rows = sample()
    original = deepcopy(rows)
    scheduled, info = policy.schedule(rows)
    assert policy.schedule(rows) == (scheduled, info)
    assert rows == original
    assert sorted(map(policy.digest, rows)) == sorted(map(policy.digest, scheduled))
    assert scheduled[-2:] == rows[-2:]
    assert info["longest_run_before"] == 2 and info["longest_run_after"] == 1
    assert info["ordered_sha256"] == policy.digest(scheduled)
    assert info["train"]["missing_kinds"] == ["role"]
    assert info["train"]["cues"] == {
        "citation_only": 2,
        "over_abstention": 1,
        "unsupported_answer": 3,
        "order_sensitive": 1,
        "near_wording": 1,
    }
    serialized = json.dumps(info, ensure_ascii=False)
    assert all(row["chosen"] not in serialized and row["id"] not in serialized for row in rows)
    assert all(policy.digest(row) not in serialized for row in rows[-2:])
    for row in rows[-2:]:
        row.update(error_kind="role", chosen="开发集变化")
    updated, other = policy.schedule(rows)
    assert scheduled[:-2] == updated[:-2] and other["train"] == info["train"]


def test_one_family_concentration_and_missing_strata():
    rows = sample()
    for row in rows[:-2]:
        row.update(error_kind="fact", family_id="same")
    scheduled, info = policy.schedule(rows)
    assert scheduled == rows
    assert info["train"]["majority_family"] and info["train"]["majority_kind"]
    assert info["train"]["largest_family"] == 8
    assert len(info["train"]["missing_kinds"]) == 4


def test_required_partitions_and_ids():
    rows = sample()
    for malformed in (
        rows[:-2],
        rows[-2:],
        rows + rows[:1],
        [*rows[:-1], {**rows[-1], "split": "unknown"}],
    ):
        with pytest.raises(ValueError):
            policy.schedule(malformed)


def test_margin_mining_tracks_only_training_failures():
    rows = sample()
    lineage = [{"row_sha256": policy.digest(r)} for r in rows]
    scores = {
        "train": [(-2, -1, 5, 1), (-3, -1, 2, 2), (-1, -1, 2, 2)] + [(-1, -2, 2, 2)] * 5,
        "dev": [(-4, -1, 1, 2)] * 2,
    }
    result = analysis.summarize(rows, lineage, scores)
    assert result["train"]["wins"] == 5 and result["train"]["per_token_wins"] == 6
    assert [r["margin"] for r in result["train"]["misses"]] == [-2, -1, 0]
    assert result["dev"]["wins"] == 0 and "misses" not in result["dev"]
    assert all(policy.digest(row) not in json.dumps(result) for row in rows[-2:])
    with pytest.raises(ValueError):
        analysis.summarize(rows, lineage[:-1], scores)
    scores["dev"][0] = (float("nan"), -1, 1, 1)
    with pytest.raises(ValueError):
        analysis.summarize(rows, lineage, scores)


def test_legacy_and_missing_panel_fail_prior_to_model_load(monkeypatch):
    monkeypatch.setattr(cli, "preflight", lambda args: ({"holdouts": ["P16"]}, [], []))
    with pytest.raises(ValueError, match="P17"):
        analysis.analyze(Namespace())


def test_diagnostics_repeat_approval_and_adapter_checks(monkeypatch, tmp_path):
    import sys
    from types import SimpleNamespace

    from scripts import p12

    report = {
        "holdouts": list(cli.PANEL_HOLDOUTS),
        "quality": {"policy": policy.POLICY},
        "synthetic": True,
        "lineage": [],
    }
    args = Namespace(model=tmp_path / "base", candidate=[tmp_path / "first"])
    monkeypatch.setitem(
        sys.modules,
        "torch",
        SimpleNamespace(
            manual_seed=lambda _: None,
            use_deterministic_algorithms=lambda _: None,
            set_num_threads=lambda _: None,
        ),
    )
    monkeypatch.setattr(cli, "preflight", lambda args: (report, [], []))
    monkeypatch.setattr(p12, "load_base", lambda *_: (None, None))
    monkeypatch.setattr(p12, "base_digest", lambda _: "digest")
    monkeypatch.setattr(analysis.p12_train, "load_adapter", lambda *_: None)
    monkeypatch.setattr(analysis, "_measure", lambda *_: {"train": {}, "dev": {}})
    monkeypatch.setattr(p12, "check_binding", lambda *_: {"adapter_sha256": "fixed"})
    assert analysis.analyze(args)["candidates"][0]["adapter_sha256"] == "fixed"
    changing = iter(["first", "different"])
    monkeypatch.setattr(p12, "check_binding", lambda *_: {"adapter_sha256": next(changing)})
    with pytest.raises(ValueError, match="候选运行"):
        analysis.analyze(args)
    approvals = iter([report, {}])
    monkeypatch.setattr(cli, "preflight", lambda args: (next(approvals), [], []))
    with pytest.raises(ValueError, match="授权"):
        analysis.analyze(args)
