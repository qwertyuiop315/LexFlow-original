"""Isolated pair training, leakage and promotion gates for the P9 reranker."""

import json

import numpy as np
import pytest

from app.services import learning_ranker as ranker


def examples(count=3):
    return [
        {
            "topic": str(index),
            "sources": [f"{index}/{i}"],
            "x": ranker.features(str(index), "relevant", [str(index) + text], i),
            "positive": bool(i),
            "hard": False,
        }
        for index in range(count)
        for i, text in enumerate(("待确认。", "已签收。"))
    ]


def test_pairwise_lora_updates_both_factors_only_and_roundtrips():
    samples = examples()
    before = ranker._BASE.copy()
    result = ranker.train(samples)
    weights = json.loads(json.dumps(result["weights"]))
    assert "已签收" not in str(weights)
    assert result == ranker.train(list(reversed(samples)))
    assert result["metrics"]["passed"]
    assert result["metrics"]["train_pairs"] == 2 and result["metrics"]["test_pairs"] == 1
    assert result["metrics"]["baseline"] == 0 and result["metrics"]["candidate"] == 1
    assert np.array_equal(before, ranker._BASE)
    assert not np.array_equal(weights["a"], np.random.default_rng(100).normal(0, 0.15, (2, 16)))
    assert 0 < np.linalg.matrix_rank(ranker._adapter(weights)) <= 2
    negative, positive = [sample["x"] for sample in samples[:2]]
    assert ranker.score(None, negative) > ranker.score(None, positive)
    assert ranker.score(weights, negative) < ranker.score(weights, positive)
    repeat = ranker.train(samples, weights)["metrics"]
    assert repeat["candidate"] == repeat["current"] == 1 and not repeat["passed"]


def test_held_out_labels_do_not_drive_training_or_allow_regression():
    samples = examples()
    fit = ranker.train(samples)
    for sample in samples:
        if sample["topic"] not in fit["weights"]["topics"]:
            sample["positive"] = not sample["positive"]
    changed = ranker.train(samples)
    assert changed["weights"] == fit["weights"]
    assert changed["metrics"]["baseline"] == 1 and changed["metrics"]["candidate"] == 0
    assert not changed["metrics"]["passed"]


def test_transitive_source_overlap_including_unpaired_topic():
    samples = examples(4)
    samples.append(dict(samples[0], topic="bridge", sources=["0/0", "1/1"]))
    samples[4]["sources"].append("1/0")
    with pytest.raises(ValueError, match="独立问题"):
        ranker.train(samples)
    samples.extend(examples(5)[-2:])
    fit = ranker.train(samples)
    assert not set(fit["weights"]["topics"]) & {"0", "1", "2", "bridge"}
    assert fit["metrics"]["test_pairs"] == 3


def test_no_holdout_from_any_previously_seen_topic_or_source():
    weights = ranker.train(examples())["weights"]
    samples = examples(4)
    samples[0]["sources"].append("1/1")
    new = ranker.train(samples, weights)["weights"]
    assert new["topics"] == ["0", "1", "2"]
    assert set(new["sources"]) >= set(weights["sources"])
    with pytest.raises(ValueError, match="历史训练"):
        ranker.train(examples(), new)


def test_hard_examples_affect_gradients():
    samples = examples()
    samples[-1]["x"] = ranker.features("2", "counter", ["对方不同意2"], 1)
    before = ranker.train(samples)
    samples[-1]["hard"] = True
    after = ranker.train(samples)
    assert before["weights"]["b"] != after["weights"]["b"]


def test_no_content_signal_cannot_learn_to_invert_positions():
    samples = examples()
    for sample in samples:
        sample["x"] = ranker.features("交付", "relevant", ["已交付"], int(sample["positive"]))
    assert not ranker.train(samples)["metrics"]["passed"]


def test_decline_trivial_leaking_or_corrupt_data():
    samples = examples()
    for data in ([], samples[:5], samples * 41):
        with pytest.raises(ValueError):
            ranker.train(data)
    samples[0]["sources"] = samples[1]["sources"]
    with pytest.raises(ValueError):
        ranker.train(samples)
    samples = examples()
    samples[0]["x"][4] = float("nan")
    with pytest.raises(ValueError, match="特征"):
        ranker.train(samples)
    with pytest.raises(ValueError, match="参数"):
        ranker.score({"a": [], "b": []}, samples[1]["x"])


@pytest.mark.parametrize(
    "text",
    [
        "并未签收。",
        "签收记录系伪造。",
        "推测已签收。",
        "若已签署则付款。",
        "是否签收？",
        "无支付凭证。",
        "对方否认已交付。",
    ],
)
def test_disputed_or_conditional_receipt_is_not_affirmation(text):
    assert not ranker._affirmed(text)
    assert ranker._affirmed(text + "另一期已签收。")
