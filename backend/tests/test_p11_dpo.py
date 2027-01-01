"""No model files or optional training packages required for these boundary tests."""

import json
from hashlib import sha256

import pytest

from app.services import dpo_data as dpo


def load(tmp_path, data):
    path = tmp_path / "pairs.json"
    path.write_text(json.dumps(data), encoding="utf8")
    return dpo.load_package(path)


def test_dpo_case_split_and_integrity(tmp_path):
    data = dpo.synthetic_package()
    for n, case in enumerate(data["cases"]):
        case["pairs"].append(
            {"prompt": f"second {n}", "chosen": f"first {n}", "rejected": f"last {n}"}
        )
    result = load(tmp_path, data)
    assert result["dataset_sha256"] == sha256((tmp_path / "pairs.json").read_bytes()).hexdigest()
    assert (result["train_cases"], result["test_cases"]) == (8, 2)
    assert (len(result["train"]), len(result["test"])) == (16, 4)
    for case in data["cases"]:
        first, second = case["pairs"]
        assert (first in result["test"]) == (second in result["test"])
    data["cases"].reverse()
    assert load(tmp_path, data)["test"] == result["test"]
    assert "group" not in json.dumps(result)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("authorized", 1),
        ("authorized", False),
        ("redaction_reviewed", "true"),
        ("redaction_reviewed", False),
        ("group", "real-name"),
        ("pairs", []),
        ("original_id", 10),
    ],
)
def test_dpo_reject_bad_scope(tmp_path, key, value):
    data = dpo.synthetic_package()
    data["cases"][-1][key] = value
    with pytest.raises(ValueError):
        load(tmp_path, data)


@pytest.mark.parametrize(
    "bad",
    [
        "甲方张三，",
        "138-0000-0000",
        "拨打１３８ ００００ ００００",
        "请查阅（2025）京01民终123号",
        "private@fake.invalid",
        "a\u200bb",
        " ",
        "a" * 8193,
    ],
)
def test_dpo_fail_closed_before_training(tmp_path, bad):
    data = dpo.synthetic_package()
    data["cases"][1]["pairs"][0]["rejected"] = bad
    with pytest.raises(ValueError) as caught:
        load(tmp_path, data)
    if bad.strip():
        assert bad not in str(caught.value)


@pytest.mark.parametrize("key", ["prompt", "chosen", "rejected"])
def test_dpo_overlap(tmp_path, key):
    data = dpo.synthetic_package()
    data["cases"][1]["pairs"][0][key] = data["cases"][0]["pairs"][0][key].upper().replace(" ", "  ")
    with pytest.raises(ValueError):
        load(tmp_path, data)


def test_dpo_schema(tmp_path):
    data = dpo.synthetic_package()
    with pytest.raises(ValueError):
        load(tmp_path, dict(data, purpose="case-local"))
    with pytest.raises(ValueError):
        load(tmp_path, dict(data, cases=data["cases"][:2]))
    path = tmp_path / "pairs.json"
    path.write_text('{"authorized":false,"authorized":true}')
    with pytest.raises(ValueError, match="重复字段"):
        dpo.load_package(path)
    pair = data["cases"][1]["pairs"][0]
    pair["chosen"] = pair["rejected"]
    with pytest.raises(ValueError):
        load(tmp_path, data)


def test_audit_independent_and_complete(tmp_path):
    data = dpo.synthetic_package()
    first, second = tmp_path / "first", tmp_path / "second"
    first.write_text(json.dumps(dict(data, cases=data["cases"][:6])))
    audit = dict(data, cases=data["cases"][6:])
    second.write_text(json.dumps(audit))
    result = dpo.load_package(first, second)
    assert len(result["audit"]) == sum(result["audit_sizes"]) == 4
    assert sum(result["train_sizes"]) + sum(result["test_sizes"]) == 6
    audit["cases"][0]["group"] = data["cases"][0]["group"]
    second.write_text(json.dumps(audit))
    with pytest.raises(ValueError, match="案件组"):
        dpo.load_package(first, second)


@pytest.mark.parametrize("field", ["prompt", "chosen", "rejected"])
def test_audit_placeholder_or_punctuation_overlap(tmp_path, field):
    data = dpo.synthetic_package()
    first, second = tmp_path / "first", tmp_path / "second"
    data["cases"][0]["pairs"][0][field] = "【手机号_001】何时变更？"
    data["cases"][6]["pairs"][0][field] = "【手机号_007】 何时变更。"
    first.write_text(json.dumps(dict(data, cases=data["cases"][:6])))
    second.write_text(json.dumps(dict(data, cases=data["cases"][6:])))
    with pytest.raises(ValueError, match="共享"):
        dpo.load_package(first, second)


def test_full_generation_metrics_hide_text():
    from app.services.dpo_metrics import generation_metrics

    rows = [{"chosen": "verify", "rejected": "agree"}] * 5
    stats = generation_metrics(
        rows,
        [("verify", True)] * 5,
        [("verify", True), ("agree", True), ("13800000000", True), ("verify", False), ("", True)],
    )
    assert stats["before_chosen"] == 5 and stats["after_chosen"] == 1 and stats["lost_chosen"] == 4
    assert stats["new_rejected"] == stats["flagged"] == stats["empty"] == stats["unterminated"] == 1
    assert "13800000000" not in json.dumps(stats)


def test_macro_and_length_diagnostics():
    from app.services.dpo_metrics import diagnostics

    scores = diagnostics(
        [(-3, -4)] * 3, [(-2, -3), (-3, -5), (-6, -4)], [(2, 2), (2, 2), (4, 2)], 0.1, [2, 1]
    )
    assert scores["case_macro_after"] == 0.5 and scores["case_macro_before"] == 1
    assert scores["regressed_cases"] == scores["lost_wins"] == scores["length_sign_flips"] == 1
    assert scores["reward_margin"] == pytest.approx(
        scores["reward_chosen"] - scores["reward_rejected"]
    )
    assert scores["length_normalized_wins"] == 3


def test_no_automatic_promotion_or_regression():
    from app.services.dpo_metrics import review_gate

    scores = {
        "case_macro_before": 0,
        "case_macro_after": 1,
        "before_dpo_loss": 0.7,
        "after_dpo_loss": 0.1,
        "regressed_cases": 0,
        "lost_wins": 0,
    }
    generation = {
        "before_chosen": 0,
        "after_chosen": 1,
        "lost_chosen": 0,
        "new_rejected": 0,
        "empty": 0,
        "flagged": 0,
        "unterminated": 0,
    }

    def gate(s=scores, g=generation, synthetic=False, independent=True):
        return review_gate(s, g, synthetic=synthetic, independent=independent)["status"]

    assert gate() == "manual_review_only"
    assert gate(independent=False) == gate(synthetic=True) == "blocked"
    assert gate(g=dict(generation, after_chosen=0)) == "blocked"
    for key in ["lost_chosen", "new_rejected", "empty", "flagged", "unterminated"]:
        assert gate(g={**generation, key: 1}) == "blocked"
    for key in ["regressed_cases", "lost_wins", "case_macro_before", "after_dpo_loss"]:
        assert gate(s={**scores, key: 1}) == "blocked"


def test_sft_weight_range_and_nonfinite_rejection():
    import argparse
    import os
    import runpy
    import sys
    from pathlib import Path
    from unittest.mock import patch

    with patch.dict(os.environ), patch.object(sys, "path", sys.path.copy()):
        weight = runpy.run_path(
            str(Path(__file__).resolve().parents[1] / "scripts" / "offline_dpo.py")
        )["sft_weight"]
    for value in ["nan", "inf", "-inf", "-1e-8", "1.0001"]:
        with pytest.raises(argparse.ArgumentTypeError):
            weight(value)
    assert [weight(s) for s in ("0", "0.25", "1")] == [0, 0.25, 1]
