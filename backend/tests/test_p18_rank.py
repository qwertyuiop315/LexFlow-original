from itertools import permutations

import pytest

from app.services.p12_governance import digest
from app.services.p18_rank import decide, features, fit
from scripts import p17_predict as predict
from scripts import p18_bench as bench
from scripts import p18_eval as ev


def test_frozen_and_separated():
    train, test = ev.split(bench.cases())
    assert len(train) == len(test) == 16
    model = fit(train)
    assert model.pairs == 80 and model.training == digest(train)
    with pytest.raises(ValueError, match="留出"):
        fit(train + test)
    for key in ["id", "question", "evidence"]:
        with pytest.raises(ValueError, match="重复"):
            ev.split(train + [{**test[0], key: train[0][key]}])
    assert all(set(q) == {"id", "focus", "evidence"} for q in ev.questions())


@pytest.mark.parametrize(
    "claim,text,why",
    [
        ("琴社出版《月光》", "琴社出版《月亮》", "作品"),
        ("甲方向乙方支付了押金", "乙方向甲方支付了押金", "方向"),
        ("市局验收了X31设备", "市局验收了Ｘ３２设备", "编号"),
        ("王某提交了原件", "王某提交了扫描件", "范围"),
        ("陈某演出了", "陈某拟演出", "准备"),
        ("3月4日收到", "3月5日收到", "日期"),
        ("甲方已收款，1000元", "甲方已收款，２千元", "金额"),
        ("2025-01-03，100元", "款项3100元", "金额"),
    ],
)
def test_mismatch(claim, text, why):
    assert why in "".join(features(claim, text)[1])


def test_permutations():
    row = bench.cases()[0]
    ref = row["rubric"]
    facts = row["evidence"]
    votes = {k: "B" if k in ref["oppose"] else "A" for k in facts}
    for keys in permutations(facts):
        items = dict(zip(predict.KEYS, keys, strict=True))
        labels = {k: votes[i] for k, i in items.items()}
        result, _ = decide(row["question"], {k: facts[i] for k, i in items.items()}, labels, labels)
        for role in ["support", "oppose"]:
            assert [items[k] for k in result[role]] == ref[role]


def test_disagreement_and_bad_votes():
    evidence = {"E1": "甲方已收到", "E2": "甲方未收到"}
    a = {"E1": "A", "E2": "B"}
    result, trace = decide("甲方已收到", evidence, a, dict(a, E2="A"))
    assert result == {"abstain": True, "support": [], "oppose": []}
    assert trace["E2"]["reasons"] == ["两次方向不一致"]
    for b in [{}, dict(a, E2="正")]:
        with pytest.raises(ValueError):
            decide("甲方已收到", evidence, a, b)


def test_replay_and_tamper():
    questions = ev.questions()
    labels = list("ABCCC" * (len(questions) // 2) + "CCCBA" * (len(questions) // 2))
    run = {
        "questions": digest(questions),
        "prompts": digest(predict.individual(questions)),
        "labels": labels,
        "answers": predict.decode_single(questions, labels),
    }
    grade = ev.grade(run)
    assert not grade["changed"] and grade["results"]["p18"]["ranked"]["total"] == 16
    assert grade["results"]["p17"]["single"]["total"] == 18
    for key in ("questions", "prompts", "answers"):
        with pytest.raises(ValueError):
            ev.grade({**run, key: None})
    labels[0] = "C"
    with pytest.raises(ValueError):
        ev.grade(run)


def test_regressions_block_even_with_overall_win():
    def scores(outcomes):
        return {
            "passed": sum(outcomes),
            "unsafe_answers": 0,
            "false_abstentions": 0,
            "cases_with_reversal": 0,
            "cases_with_distractor": 0,
            "rows": [{"id": i, "passed": v} for i, v in enumerate(outcomes)],
        }

    a = scores([1, 0, 0])
    b = scores([0, 1, 1])
    group = {"rules": a, "ranked": a}
    assert ev.gate({"p17": group, "p18": group})["status"] == "manual_review"
    g = ev.gate({"p17": group, "p18": {"rules": a, "ranked": b}})
    assert g["status"] == "blocked" and g["failures"]["p18"]["lost"] == [0]


def test_amount_equivalence():
    claim = "收到3.2万元"
    assert not features(claim, "收到３２，０００元")[1]
    assert features(claim, "收到3.2元")[1] == ["金额不同"]


@pytest.mark.parametrize("field", ["prompt", "chosen", "rejected"])
def test_short_numeric_holdout(field):
    from app.services.p14_governance import _check_near

    cases = [{"question": "是否已履行", "evidence": {"E1": "远航收到6万元保证金"}}]
    row = {
        "prompt": "材料\nE1 其他\n问题\n已履行吗",
        "chosen": "没有",
        "rejected": "有",
        "split": "train",
    }
    _check_near([row], cases)
    row[field] += "据称远航收到８０万元保证金。"
    with pytest.raises(ValueError, match="近重复"):
        _check_near([row], cases)
