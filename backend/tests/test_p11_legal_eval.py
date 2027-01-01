"""P11 public benchmark smoke, scoring and anti-false-positive tests."""

import json

import pytest

from scripts import benchmark_p11_legal as bench


def answers(cases):
    return [{k: c[k] for k in ("id", "answer", "basis")} for c in cases]


def test_real_local_review_and_export(tmp_path):
    report = tmp_path / "report.json"
    questions = tmp_path / "questions.json"
    assert bench.main(["--report", str(report), "--questions", str(questions)]) == 0
    data = json.loads(report.read_text("utf8"))
    assert data["scope"] == "retrieval-only" and data["issues"] is None
    assert len(data["retrieval"]["rows"]) == 32
    assert len(data["retrieval"]["by_domain"]) == 2
    exam = json.loads(questions.read_text("utf8"))
    assert len(exam) == 8 and all(set(q) == {"id", "issue", "facts", "options"} for q in exam)
    assert all(c["source"].startswith("https://ipc.court.gov.cn/") for c in bench.load())


def test_abstaining_everywhere_fails(monkeypatch):
    monkeypatch.setattr(
        bench.agent_review, "run", lambda *_: {"findings": [], "warnings": ["empty"]}
    )
    result = bench.retrieve(bench.load())
    assert result["metrics"]["abstention"] == 1
    assert not result["passed"] and result["metrics"]["mrr"] == 0


def test_invalid_offsets_not_counted(monkeypatch):
    ref = {"passage_id": 1, "start": -1, "end": 1}
    monkeypatch.setattr(bench.agent_review, "run", lambda *_: {"findings": [{"refs": [ref]}]})
    result = bench.retrieve(bench.load())
    assert not result["passed"] and result["metrics"]["valid_spans"] == 0
    assert result["metrics"]["abstention"] == 0 and result["metrics"]["recall_at_3"] == 0


def test_issue_gate_independent_of_evidence_gate(tmp_path):
    cases = bench.load()
    gold = answers(cases)
    assert bench.issues(cases, json.dumps(gold))["metrics"] == dict.fromkeys(bench.ISSUE_GATE, 1)
    for item in gold:
        item["answer"] = "B" if item["answer"] == "A" else "A"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(gold), encoding="utf8")
    assert bench.main(["--predictions", str(bad)]) == 1
    result = bench.issues(cases, json.dumps(gold))
    assert result["metrics"] == {"accuracy": 0, "citation_f1": 1, "joint_exact": 0}
    wrong = [dict(item, basis=[1]) for item in answers(cases)]
    result = bench.issues(cases, json.dumps(wrong))
    assert not result["passed"] and result["metrics"]["accuracy"] == 1


@pytest.mark.parametrize(
    "change",
    [
        {"basis": [1, 1]},
        {"basis": [0]},
        {"basis": [5]},
        {"basis": [True]},
        {"answer": "Z"},
        {"id": "IP02"},
        {"reason": "hidden"},
    ],
)
def test_malformed_entries_rejected(change):
    cases = bench.load()
    rows = answers(cases)
    rows[0].update(change)
    with pytest.raises(ValueError):
        bench.issues(cases, json.dumps(rows))


def test_missing_or_duplicate_answer_rejected():
    cases = bench.load()
    rows = answers(cases)
    for invalid in (rows[:-1], [*rows, rows[0]]):
        with pytest.raises(ValueError):
            bench.issues(cases, json.dumps(invalid))


def test_challenge_frozen_and_disjoint(tmp_path):
    original, challenge = bench.load(), bench.load("challenge")
    for field in ("id", "docket", "source"):
        assert {c[field] for c in original}.isdisjoint(c[field] for c in challenge)
    assert all(v["source"].startswith("https://ipc.court.gov.cn/") for v in challenge)
    for group, digest in [
        ("original", "ea15d794cf84142d304b1cea4126b4b81a2001c6f5403fad1d27b874978889df"),
        ("challenge", "a833b432331b1de33b9add74a3a678c15618da2e60201bea92c9f6b7d5ab983f"),
    ]:
        report = tmp_path / group
        assert bench.main(["--cohort", group, "--report", str(report)]) == 0
        loaded = json.loads(report.read_text("utf8"))
        assert loaded["sha256"] == digest
        assert len(loaded["retrieval"]["rows"]) == 4 * len(bench.load(group))
        assert bench.main(["--cohort", group, "--baseline", str(report)]) == 0
    with pytest.raises(SystemExit):
        bench.main(["--baseline", str(tmp_path / "challenge")])


def test_overretrieval_penalized_despite_full_recall(monkeypatch):
    def everything(parts, data, query):
        return {
            "findings": [
                {"refs": [{"passage_id": p["id"], "start": 0, "end": p["end"]} for p in parts]}
            ]
        }

    monkeypatch.setattr(bench.agent_review, "run", everything)
    report = bench.retrieve(bench.load())
    assert report["metrics"]["recall_at_3"] == 1 and report["metrics"]["mrr"] == 1
    assert report["metrics"]["exact_evidence"] == 0
    assert {"overall.precision_at_3", "overall.span_precision"} <= set(report["failed_gates"])


def test_repeating_identical_citation_counts_once_but_costs_attention(monkeypatch):
    cases = bench.load()
    first = cases[0]["facts"][1]
    ref = {"passage_id": 2, "start": 0, "end": len(first)}
    monkeypatch.setattr(bench.agent_review, "run", lambda *_: {"findings": [{"refs": [ref]}] * 4})
    row = bench.retrieve(cases)["rows"][0]
    assert row["recall_at_3"] == 1 and row["precision_at_3"] == pytest.approx(1 / 3)
    assert row["span_precision"] == 0.25 and row["extra_chars"] == 3 * len(first)
    assert row["exact_evidence"] == 0


def test_domain_gate_and_per_task_regression(tmp_path, monkeypatch):
    result = bench.grade(
        [{"domain": d, "score": s} for d, s in [("easy", 1), ("easy", 1), ("hard", 0.5)]],
        {"score": 0.8},
    )
    assert result["metrics"]["score"] > 0.8 and result["failed_gates"] == ["hard.score"]
    path = tmp_path / "reference.json"
    assert bench.main(["--report", str(path)]) == 0
    reference = json.loads(path.read_text("utf8"))
    original = bench.retrieve

    def simulate_regression(cases):
        report = original(cases)
        report["rows"][0]["precision_at_3"] = 0.5
        return bench.grade(report["rows"], report["gate"])

    monkeypatch.setattr(bench, "retrieve", simulate_regression)
    current = tmp_path / "current.json"
    assert bench.main(["--baseline", str(path), "--report", str(current)]) == 1
    data = json.loads(current.read_text("utf8"))
    assert data["retrieval"]["passed"] and not data["passed"]
    assert data["comparison"]["regressions"] == [
        {
            "task": "retrieval",
            "id": "IP01-1",
            "metric": "precision_at_3",
            "before": reference["retrieval"]["rows"][0]["precision_at_3"],
            "after": 0.5,
        }
    ]
    reference["retrieval"]["rows"].pop()
    path.write_text(json.dumps(reference), encoding="utf8")
    with pytest.raises(SystemExit):
        bench.main(["--baseline", str(path)])
