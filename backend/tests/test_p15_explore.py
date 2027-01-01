import pytest

from scripts.p15_explore import route


def sample():
    return {
        "id": "x",
        "question": "违约金多少元？",
        "evidence": {"E1": "违约金为320元。"},
        "documents": {"E1": "doc"},
    }


@pytest.mark.parametrize(
    "answer",
    ["20元[E1]", "320元[E2]", "320元", "320元[E1][E2]", "一审320元[E1]", "[E1]", "材料不足"],
)
def test_ungrounded(answer):
    assert route([sample()], {"x": answer})["x"] == "材料不足"


def test_unique():
    row = sample()
    assert route([row], {"x": "320元[E1]。"})["x"] == "320元[E1]"
    row["evidence"]["E1"] *= 2
    assert route([row], {"x": "320元[E1]"})["x"] == "材料不足"


def test_no_fallback_for_math():
    row = {**sample(), "question": "违约金与赔偿金合计多少元？"}
    assert route([row], {"x": "320元[E1]"})["x"] == "材料不足"
    row["question"] = "甲方违约金与乙方违约金合计多少元？"
    row["evidence"]["E1"] = "甲方违约金30元。乙方违约金50元。"
    assert route([row], {"x": "30元[E1]"})["x"] == "80元[E1]"
