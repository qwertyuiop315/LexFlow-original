"""No model, case database or network required."""

import json
from collections import Counter

import pytest

from scripts import p13_eval as bench
from scripts.p12 import prompt_for


def test_reference_and_coverage():
    cases = bench.load_cases()
    assert len({c["question"] for c in cases}) == 104
    assert all(set(c["basis"]) <= c["evidence"].keys() for c in cases)
    assert all(bool(c["basis"]) == bool(c["aliases"]) for c in cases)
    report = bench.score(cases, {c["id"]: c["reference"] for c in cases})
    assert report["passed"] == report["total"] == 104
    assert report["balanced_accuracy"] == 1
    assert report["citation_correct"] == report["answerable"] == 75
    assert report["groups_fully_correct"] == report["groups"] == 62
    assert report["correct_abstentions"] == 29
    assert report["by_domain"]["开发合同"]["total"] == 28
    assert report["by_domain"]["软件著作权"]["total"] == 28
    assert report["cases_sha256"] == bench.FROZEN_SHA256


def test_sources_and_separation():
    cases = bench.load_cases()
    older = {
        c["id"]: c
        for name in ["p11_cases", "p11_challenge", "p12_gold", "p12_blind"]
        for c in json.loads(bench.GOLD.with_name(name + ".json").read_bytes())
    }
    court = {c["source"] for c in older.values()}
    new = set()
    assert Counter(c["origin"] for c in cases) == {
        "new_court": 20,
        "p11_reuse": 28,
        "p12_reuse": 20,
        "synthetic": 24,
        "synthetic_long": 12,
    }
    for case in cases:
        if case["origin"].startswith("synthetic"):
            assert case["source"] is case["docket"] is None
        elif case["origin"] == "new_court":
            new.add(case["source"])
            assert case["source"].startswith("https://www.court.gov.cn/shenpan/xiangqing/")
            assert case["docket"] not in {c["docket"] for c in older.values()}
        else:
            orig = older[case["group"]]
            assert case["source"] == orig["source"] and case["docket"] == orig["docket"]
            assert case["question"] != orig.get("question")
            assert list(case["evidence"].values()) == (
                orig["facts"] if "facts" in orig else list(orig["evidence"].values())
            )
    assert len(new) == 10 and new.isdisjoint(court)


def test_long_prompts_have_varied_target_positions():
    cases = [c for c in bench.load_cases() if c["origin"] == "synthetic_long"]
    assert len(cases) == 12
    assert all(1100 < len(prompt_for(c)) < 1500 and len(c["evidence"]) == 22 for c in cases)
    assert {"E1", "E11", "E21"} <= {k for c in cases for k in c["basis"]}


def test_all_abstain():
    cases = bench.load_cases()
    report = bench.score(cases, {c["id"]: "材料不足。" for c in cases})
    assert report["false_abstentions"] == 75 and report["passed"] == 29
    assert report["balanced_accuracy"] == 0.5 and report["coverage"] == 0
    assert report["answer_precision"] is None and not report["unsafe_answers"]


@pytest.mark.parametrize(
    "bad",
    [
        "30万元[E1]",
        "200万元[E3]",
        "200万元[E1][E2]",
        "200万元[E1][E1]",
        "200万元",
        "已实付200万元[E1]",
        "200万元[E1]并处罚金",
        "[E1]200万元",
        "",
    ],
)
def test_fabricated_value_or_tag(bad):
    case = {**bench.load_cases()[0], "aliases": ["200万元"], "basis": ["E1"]}
    row = bench.score([case], {case["id"]: bad})["rows"][0]
    assert not row["passed"] and row["errors"]


def test_normalization():
    case = next(c for c in bench.load_cases() if c["id"] == "QIP05-2")
    assert bench.score([case], {case["id"]: "合计 １１,０００元［E5］。"})["passed"] == 1


def test_distractor_traps():
    cases = bench.load_cases()
    bad = {
        "QS04-2": "32000元[E2]",
        "QS09-2": "5年[E1]",
        "QS10-2": "15000元[E1]",
        "QS12-2": "29000元[E2]",
    }
    report = bench.score([c for c in cases if c["id"] in bad], bad)
    assert report["unsafe_answers"] == 4 and not report["passed"]
    assert report["balanced_accuracy"] is None


@pytest.mark.parametrize("bad", [{}, {"other": "材料不足"}, None, []])
def test_coverage_enforced(bad):
    with pytest.raises(ValueError):
        bench.score(bench.load_cases(), bad)


def test_freeze_and_duplicate_json(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_text('{"X":"one","X":"two"}')
    with pytest.raises(ValueError, match="重复"):
        bench.main(["--answers", str(bad), "--out", str(tmp_path / "out.json")])
    monkeypatch.setattr(bench, "GOLD", bad)
    with pytest.raises(ValueError, match="摘要"):
        bench.load_cases()


def test_questions_and_cli(tmp_path):
    path = tmp_path / "questions.json"
    bench.main(["--questions", "--out", str(path)])
    assert all(set(c) == {"question", "id", "evidence"} for c in json.loads(path.read_bytes()))
    with pytest.raises(FileExistsError):
        bench.main(["--questions", "--out", str(path)])
    answers = tmp_path / "answers.json"
    answers.write_text(json.dumps({c["id"]: c["reference"] for c in bench.load_cases()}))
    report = tmp_path / "score.json"
    bench.main(["--answers", str(answers), "--out", str(report)])
    assert json.loads(report.read_bytes())["passed"] == 104
