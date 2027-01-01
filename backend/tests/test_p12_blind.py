"""Holdout integrity, disjointness, and scorer compatibility without model access."""

import json

from app.services.p12_governance import validate_dataset
from scripts import p12_eval as bench

BLIND_SHA256 = "6e4b5c6e57bb438c2070ca26eae28bf7d14f5f96f6f6c181272b1c9c442eadaa"


def _read(filename="p12_blind.json"):
    return json.loads(bench.GOLD.with_name(filename).read_text("utf8"))


def test_frozen_blind_compatible():
    cases = _read()
    report = bench.score(cases, {c["id"]: c["reference"] for c in cases})
    assert report["cases_sha256"] == BLIND_SHA256
    assert report["total"] == report["passed"] == 7
    assert report["citation_correct"] == report["answerable"] == 5
    assert bench.score(cases, {c["id"]: "材料不足" for c in cases})["passed"] == 2
    assert all(set(q) == {"id", "question", "evidence"} for q in bench.questions(cases))
    for case in cases:
        assert case["source"].startswith("https://www.court.gov.cn/shenpan/xiangqing/")
        assert set(case["basis"]) <= case["evidence"].keys()
        assert set(case) == set(bench.load_cases()[0])


def test_holdout_not_in_prior_sets():
    cases = _read()
    public = bench.load_cases()
    earlier = public + _read("p11_cases.json") + _read("p11_challenge.json")
    for key in ("source", "id", "docket"):
        values = {c[key] for c in cases}
        assert len(values) == len(cases)
        assert values.isdisjoint(c[key] for c in earlier)
    validate_dataset(_read("p12_demo.json"), {}, public + cases)


def test_swapped_citations_and_empty_responses_fail():
    cases = _read()
    answers = {}
    for case in cases:
        wrong = next(k for k in case["evidence"] if k not in case["basis"])
        answers[case["id"]] = (
            bench.TAG.sub(f"[{wrong}]", case["reference"]) if case["basis"] else ""
        )
    assert bench.score(cases, answers)["passed"] == 0
