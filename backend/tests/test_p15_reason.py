import pytest

from app.services.p15_reason import calculate, infer, plan
from scripts import p15_eval, p15_predict, p15_verify


@pytest.mark.parametrize(
    "x,y,op,unit,expected",
    [
        ("1.2万元", "200.11元", "subtract", "元", "11799.89元"),
        ("0.001亿元", "100,000.01元", "subtract", "元", "-0.01元"),
        ("0.2元", "0.1元", "sum", "万元", "0.00003万元"),
        ("2024年2月28日", "2024年3月1日", "difference", "天", "2天"),
        ("2023年12月31日", "2024年1月1日", "difference", "个月", "1个月"),
        ("1，300元", "0.2万元", "difference", "元", "700元"),
    ],
)
def test_exact(x, y, op, unit, expected):
    assert calculate(x, y, op, unit) == expected


@pytest.mark.parametrize(
    "x,y,op,unit",
    [
        ("2023年2月29日", "2023年3月1日", "difference", "天"),
        ("2024年3月", "2024年4月", "difference", "天"),
        ("约12元", "4元", "sum", "元"),
        ("12,12元", "2元", "sum", "元"),
        ("3元", "1美元", "sum", "元"),
        ("1万元", "2024年3月", "difference", "个月"),
        ("2024年3月", "2024年4月", "sum", "个月"),
        ("1元", "2元", "divide", "元"),
        ("9" * 25 + "元", "1元", "sum", "元"),
    ],
)
def test_invalid(x, y, op, unit):
    with pytest.raises(ValueError):
        calculate(x, y, op, unit)


def task():
    return {
        "id": "a",
        "question": "甲方违约金与乙方违约金合计多少元？",
        "evidence": {"E1": "甲方违约金30元。", "E2": "乙方违约金50元。"},
        "documents": {"E1": "doc", "E2": "doc"},
    }


def test_two_operands_and_blind_queue():
    row = task()
    result = p15_predict.run([row], [{"a": "材料不足"}])
    d = result["decisions"]["a"]
    assert d["answer"] == "80元[E1][E2]"
    assert "【30元】" in p15_verify.prompt(row, d)
    assert result["review_only"][0]["priority"] == 5
    assert "甲方" not in str(result["review_only"])
    d["spans"][0]["start"] += 1
    with pytest.raises(ValueError):
        p15_verify.prompt(row, d)


@pytest.mark.parametrize(
    "change",
    [
        {"documents": {"E1": "d", "E2": "other"}},
        {"evidence": {"E1": "丙方违约金30元。", "E2": "乙方违约金50元。"}},
        {"evidence": {"E1": "甲方违约金约30元。", "E2": "乙方违约金50元。"}},
        {"question": "甲方违约金与乙方违约金实际合计多少元？"},
    ],
)
def test_abstain(change):
    assert p15_predict.one({**task(), **change})["status"] == "withheld"


def test_no_labels_or_incomplete_proposals():
    for rows in (
        [],
        [task(), task()],
        [{**task(), "aliases": ["80元"]}],
        [{**task(), "documents": {}}],
    ):
        with pytest.raises(ValueError):
            p15_predict.run(rows, [])
    with pytest.raises(ValueError):
        p15_predict.run([task()], [{}])


def test_no_double_count():
    q = task()["question"]
    r = {"key": "E1", "text": "30元", "start": 8, "end": 11}
    assert infer(q, {"E1": "甲方乙方违约金为30元。"}, {"E1": "d"}, [r, r]) is None
    assert plan("从签约到立案相差几天？") == ("difference", "天")


def test_citation_offset_after_mask():
    docs = {"d": "号" + "1" * 18 + "共30元"}
    c = {"hits": [("d", 0, 23)], "evidence": {"E1": "号【已遮盖】共30元"}}
    assert p15_eval.locate(c, {"key": "E1", "start": 7, "end": 10, "text": "30元"}, docs) == (
        "d",
        20,
        23,
    )
    with pytest.raises(ValueError):
        p15_eval.locate(c, {"key": "E1", "start": 1, "end": 6, "text": "【已遮盖】"}, docs)


def test_verifier_cannot_change_answer():
    rows = [task()]
    run = p15_predict.run(rows, [])
    scores = {
        "model_digest": "0" * 64,
        "input_digest": run["input_digest"],
        "answers": {"a": "材料不足"},
        "margins": {"a": [1, -1]},
    }
    assert p15_eval.verify(rows, run["decisions"], scores) == scores["answers"]
    for update in (
        {"answers": {"a": "1元[E1]"}},
        {"margins": {"a": [1, float("nan")]}},
        {"margins": {}},
        {"input_digest": "0" * 64},
    ):
        with pytest.raises(ValueError):
            p15_eval.verify(rows, run["decisions"], {**scores, **update})


def test_paired_groups_and_failures():
    rows = [
        {
            "id": i,
            "group": g,
            "passed": False,
            "answerable": True,
            "abstained": False,
            "errors": ["citation"],
        }
        for i, g in enumerate(["a", "a", "b"])
    ]
    assert p15_eval.errors(rows) == {"citation_only": 3}
    alt = [{**r, "passed": True} for r in rows]
    assert p15_eval.paired(rows, alt) == {
        "groups": 2,
        "won": 2,
        "tied": 0,
        "lost": 0,
        "accuracy_delta": 1,
        "bootstrap_95": [1, 1],
    }
    with pytest.raises(ValueError):
        p15_eval.paired(rows, alt[::-1])
