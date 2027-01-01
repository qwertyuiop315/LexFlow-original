import json

import pytest

from scripts import p12_eval as bench


def test_gold_coverage_and_no_p11_overlap():
    cases = bench.load_cases()
    assert len(cases) == 13
    assert all(c["source"].startswith("https://www.court.gov.cn/shenpan/xiangqing/") for c in cases)
    for name in ("p11_cases.json", "p11_challenge.json"):
        older = json.loads(bench.GOLD.with_name(name).read_text("utf8"))
        assert not {c["docket"] for c in cases}.intersection(c["docket"] for c in older)
    report = bench.score(cases, {c["id"]: c["reference"] for c in cases})
    assert report["cases_sha256"] == bench.FROZEN_SHA256
    assert report["passed"] == report["total"] == 13
    assert report["answerable"] == report["citation_correct"] == 9
    assert all(r["passed"] and not r["errors"] for r in report["rows"])
    refusal = bench.score(cases, dict.fromkeys((c["id"] for c in cases), "材料不足。"))
    assert refusal["passed"] == 4 and refusal["false_abstentions"] == 9


def test_changed_gold_refused(tmp_path, monkeypatch):
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(bench.load_cases()[:-1]), "utf8")
    monkeypatch.setattr(bench, "GOLD", changed)
    with pytest.raises(ValueError, match="frozen"):
        bench.load_cases()


@pytest.mark.parametrize(
    ("qid", "answer", "error"),
    [
        ("ZH273", "应于30日内给付[E1]", "citation"),
        ("ZH273", "30日内[E2][E2]", "citation"),
        ("ZH273", "应于30日内[E2][E99]", "citation"),
        ("ZH273", "[E2]30日内给付", "citation"),
        ("ZH273", "应于30日内给付[E2]。", ""),
        ("ZH273", "应于130日内给付[E2]", "number"),
        ("ZH273", "根据民法典第九条应于30日内给付[E2]", "unsupported_law"),
        ("ZH274", "零台[E2]", "expected_abstention"),
        ("ZH274", "材料不足[E2]", "expected_abstention"),
        ("ZH274", "", "expected_abstention"),
        ("ZH276", "未驳回再审申请[E2]", "contradiction"),
        ("ZH279", "经济损失为2,612,827元［E1］。", ""),
        ("ZH279", "经济损失为2612827元，另赔10万元[E1]", "number"),
        ("ZH280", "驳回全部请求[E2]", "missing_point"),
        ("ZH281", "撤销一审并维持二审[E1]", "contradiction"),
        ("ZH285", "法院宣告争议商标无效[E1]", "contradiction"),
    ],
)
def test_scoring(qid, answer, error):
    cases = [c for c in bench.load_cases() if c["id"] == qid]
    row = bench.score(cases, {qid: answer})["rows"][0]
    assert row["passed"] == (not error)
    if error:
        assert error in row["errors"]


def test_cli(tmp_path):
    output = tmp_path / "questions.json"
    assert bench.main(["--questions", "--out", str(output)]) == 0
    assert all(
        set(q) == {"id", "question", "evidence"} for q in json.loads(output.read_text("utf8"))
    )
    answers = tmp_path / "answers.json"
    report = tmp_path / "report.json"
    args = ["--answers", str(answers), "--out", str(report)]
    for bad in ('{"a":"b","a":"c"}', "{}", "[]"):
        answers.write_text(bad, "utf8")
        with pytest.raises(ValueError):
            bench.main(args)
        assert not report.exists()
    answers.write_text(json.dumps({c["id"]: c["reference"] for c in bench.load_cases()}), "utf8")
    assert bench.main(args) == 0
    assert json.loads(report.read_text("utf8"))["passed"] == 13
    with pytest.raises(FileExistsError):
        bench.main(args)
