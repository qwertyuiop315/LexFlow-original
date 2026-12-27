from collections import Counter
import json
from pathlib import Path
import pytest
from release_eval import (
    classify,
    rate,
    stats,
    unique_pair,
    mixed,
    predict,
    read,
    P,
    POLICY,
    digest,
)
from style_model import load
from documents import analyze


def test_thresholds_and_missing_denominator():
    assert [classify(x) for x in (None, 0, 0.2, 0.2001, 0.799, 0.8, 1)] == [
        None,
        0,
        0,
        None,
        None,
        1,
        1,
    ]
    assert rate(0, 0) is None
    assert rate(0, 34)[2] > 0.1
    with pytest.raises(ValueError):
        classify(float("nan"))
    report = stats(Counter(tp=1, fn=255, tn=34, abstain_human=320, abstain_ai=98))
    assert report["all_recall"][0] == round(1 / 354, 7) and not report["metrics_pass"]
    assert stats(Counter(tn=1000, tp=1000))["metrics_pass"]


def test_no_leakage_and_digest(tmp_path):
    seen = set()
    assert unique_pair("a b", "cat", seen)
    assert not unique_pair("ab", "dog", seen)
    assert not unique_pair("abc", "abc", seen)
    path = tmp_path / "sample.jsonl"
    path.write_bytes(b"{}")
    with pytest.raises(ValueError):
        read(path, "0" * 64)


def test_disabled_rules_still_work(monkeypatch):
    monkeypatch.setenv("LEXFLOW_ORIGIN_STYLE_DISABLED", "1")
    r = analyze(("由AI生成\u200b" + "测试" * 100).encode(), "a.txt")
    assert r["document"]["scoring_disabled"] and r["document"]["wording"] == 1
    assert r["document"]["units"][0]["score"] is None
    assert r["document"]["generation_coverage"] is None
    with pytest.raises(ValueError):
        predict("测试" * 100, "txt")


def test_mixed_and_unsupported():
    assert mixed("短文\n第二段", "示例") == [None, None]
    assert predict("int test(){return 5;}", "cpp") is None
    assert predict("bad\x00file", "py") is None


def test_published_results():
    root = Path(__file__).parent / "examples"
    metrics = json.loads((root / "release-metrics.json").read_bytes())
    other = json.loads((root / "release-external.json").read_bytes())
    assert metrics["policy_sha256"] == digest(POLICY.read_bytes())
    assert P["low"] == 0.2 and P["high"] == 0.8
    assert all(load(k)[1] == v for k, v in metrics["models"].items())
    assert len(other["groups"]) == 40
    for group in [
        *metrics["groups"].values(),
        *other["overall"].values(),
        *other["groups"].values(),
    ]:
        assert stats(Counter(group["counts"])) == group


def test_release_gate_fails_closed():
    from release_gate import published, assess

    report = published()
    assert report["blocked"] and report["resource_pass"]
    assert "law" in report["failed_groups"]
    root = Path(__file__).parent / "examples"
    inputs = [
        json.loads((root / f"release-{name}.json").read_bytes())
        for name in ("metrics", "external", "performance")
    ]
    inputs[2]["timings"]["txt"]["p95_ms"] = 1
    with pytest.raises(ValueError):
        assess(*inputs)
