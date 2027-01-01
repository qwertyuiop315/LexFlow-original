from copy import deepcopy

import pytest

from scripts.p19_stability import check

ROW = {
    "id": "T01",
    "focus": "应核对A9号文件",
    "evidence": {
        "E1": "是A9",
        "E2": "否A9",
        "E3": "是另证",
        "E4": "其他",
        "E5": "无关",
        "L1": "目录9",
    },
}
ABSTAIN = {"support": [], "oppose": [], "abstain": True}
FIXED = {"support": ["E1"], "oppose": ["E2"], "abstain": False}


def by_text(row):
    return {
        "support": [k for k, text in row["evidence"].items() if text.startswith("是")],
        "oppose": [k for k, text in row["evidence"].items() if text.startswith("否")],
        "abstain": False,
    }


def test_rekey_all_orders_compare_sets_and_keep_catalog():
    original = deepcopy(ROW)
    seen = set()

    def record(row):
        assert row["id"] == "T01" and row["evidence"]["L1"] == "目录9"
        seen.add(tuple(row["evidence"].values()))
        decision = by_text(row)
        row["evidence"].clear()
        return decision

    result = check([ROW], record)
    assert original == ROW and len(seen) == 121
    assert result["stable"] and result["permutations"] == 120
    assert result["answered"] == result["fullwidth_cases"] == 1
    assert result["changed"] == 0 and result["fullwidth_changed"] == []


def test_fixed_positions_fail_except_six_permutations():
    result = check([ROW], lambda _: FIXED, fullwidth=False)
    assert not result["stable"] and result["changed_by_case"] == {"T01": 114}
    assert result["changed"] == 114 and result["fullwidth_cases"] == 0


def test_width_changes_tracked_separately_without_counting_unchanged_input():
    other = {
        "id": "T02",
        "focus": "待核对",
        "evidence": {k: v.replace("A9", "") for k, v in ROW["evidence"].items()},
    }
    result = check([ROW, other], lambda r: ABSTAIN if "Ａ９" in r["focus"] else by_text(r))
    assert not result["stable"] and result["changed"] == 0
    assert result["fullwidth_cases"] == 1 and result["fullwidth_changed"] == ["T01"]
    assert check([ROW], lambda _: ABSTAIN)["answered"] == 0


@pytest.mark.parametrize(
    "rows", [[], [ROW, ROW], [{**ROW, "rubric": {}}], [{**ROW, "evidence": {}}]]
)
def test_reject_incomplete_duplicate_or_annotated_inputs(rows):
    with pytest.raises(ValueError):
        check(rows, lambda _: pytest.fail("unexpected callback"))


@pytest.mark.parametrize(
    "bad",
    [
        None,
        {**FIXED, "support": ["E1", "E1"]},
        {**FIXED, "oppose": ["E1"]},
        {**FIXED, "oppose": ["L1"]},
        {**FIXED, "abstain": True},
        {**ABSTAIN, "abstain": False},
    ],
)
def test_reject_bad_answers_even_after_identity(bad):
    with pytest.raises(ValueError):
        check([ROW], lambda r: ABSTAIN if r == ROW else bad)
