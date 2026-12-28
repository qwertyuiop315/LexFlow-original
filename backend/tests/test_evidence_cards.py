import copy
from types import SimpleNamespace

import pytest

from app.services.evidence_cards import (
    FIRST,
    adopted_lines,
    cards_for,
    edition,
    suggest_edition,
    verified_base,
)


def record(kind="audio"):
    return {
        "state": "complete",
        "kind": kind,
        "id": "run1",
        "result_sha256": "result",
        "source_sha256": "source",
        "summary": {"band": "insufficient", "coverage": 0, "excluded": 2},
        "segments": [{"start": 0, "end": 2, "score": None, "band": "excluded"}],
    }


def test_insufficient_and_preservation():
    r = record()
    before = copy.deepcopy(r)
    base = cards_for(r)
    report = edition(base)
    assert r == before and report == edition(cards_for(r))
    assert "证据不足" in report["cards"][0]["support"]
    assert "分数=未提供" in report["cards"][-1]["observation"]
    assert report["sha256"] in adopted_lines(report)[0]
    assert edition(base, "limits")["sha256"] != report["sha256"]


@pytest.mark.parametrize("kind", ["image", "video"])
def test_visual_conflict(kind):
    r = record(kind)
    r.update(
        summary={"band": "uncertain"},
        cross_check={"agreement_samples": 2, "opposed_samples": 1},
        frames=[
            {"time": 2.4, "band": "uncertain", "model_scores": {"general": 0.9, "community": 0.1}}
        ],
    )
    report = edition(cards_for(r))
    text = "\n".join(adopted_lines(report))
    assert "明显对立采样 1" in text and "general=0.9" in text and "community=0.1" in text


def test_comparison_not_equivalent_to_infringement():
    r = record()
    r.update(
        source={"sha256": "a"},
        suspects=[{"sha256": "b"}],
        comparisons=[
            {"matched_samples": 0, "compared_samples": 96, "suspect_coverage_estimate": 0}
        ],
    )
    base = cards_for(r)
    assert base["original_sha256"] == ["a", "b"] and "未提供阳性" in base["cards"][0]["support"]
    r["comparisons"][0].update(
        matched_samples=3,
        segments=[{"source_start": 1, "source_end": 2, "suspect_start": 3, "suspect_end": 4}],
    )
    assert "原片 1–2 秒" in cards_for(r)["cards"][-1]["observation"]


@pytest.mark.parametrize(
    "raw", ["{}", "not json", '{"tip":"invented"}', '{"tip":"limits","score":1}', "[]"]
)
def test_invalid_model_output_falls_back(raw):
    base = cards_for(record())
    answer = suggest_edition(base, lambda: raw)
    assert answer == {"mode": "rule_fallback", "explanation": edition(base)}


def test_model_can_only_select_suggestion():
    base = cards_for(record())
    answer = suggest_edition(base, lambda: '{"tip":"limits"}')
    assert answer["mode"] == "llm_selected" and answer["explanation"] == edition(base, "limits")
    assert answer["explanation"]["cards"] == base["cards"]


def test_running_record_refused():
    with pytest.raises(ValueError):
        cards_for({**record(), "state": "running"})


@pytest.mark.parametrize("version", [FIRST, None])
def test_archived_cards_are_checked_in_their_own_wording(version):
    r = record()
    r["summary"] = {"band": "high", "high": 3, "low": 0, "uncertain": 0}
    stored = cards_for(r, version) if version else cards_for(r)
    artifact = SimpleNamespace(source_sha256="source", derived_sha256="result")
    payload = {"run_id": "run1", "evidence_cards": stored}
    assert verified_base(artifact, payload, r) == stored
    first = stored["cards"][0]
    assert ("提示合成线索" in first["support"]) == (version == FIRST)
    assert ("检测档位 high" in first["observation"]) == (version == FIRST)

    stored["cards"][0] = {**first, "support": "能证明是 AI 做的。"}
    with pytest.raises(ValueError, match="不一致"):
        verified_base(artifact, payload, r)


def test_unknown_card_version_refused():
    with pytest.raises(ValueError, match="版本"):
        cards_for(record(), "lexflow.evidence-cards.v9")
