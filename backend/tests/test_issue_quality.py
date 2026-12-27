from __future__ import annotations

import pytest

from app.services.issue_quality import (
    IssueQualityError,
    normalize_issue_candidates,
    policy_for_case_type,
)


def candidate(**overrides: object) -> dict[str, object]:
    value: dict[str, object] = {
        "title": "乙方是否构成违约",
        "description": "需要判断合同义务和履行期限。",
        "analysis_hint": "核验构成要件和举证责任。",
        "importance": "高",
        "issue_type": "履行与违约",
        "elements": ["合同义务", "履行期限"],
        "burden_of_proof": ["主张权利的一方证明违约事实"],
        "related_fact_ids": ["1"],
    }
    value.update(overrides)
    return value


def test_policy_is_case_type_specific() -> None:
    assert "劳动报酬" in policy_for_case_type("劳动争议").issue_types
    assert "工程价款" in policy_for_case_type("建设工程施工合同纠纷").issue_types
    assert "侵权成立" in policy_for_case_type("著作权侵权纠纷").issue_types


def test_normalize_adds_legal_question_description_and_merges_duplicates() -> None:
    result = normalize_issue_candidates(
        [
            candidate(),
            candidate(
                title="乙方是否构成违约？",
                description="还要判断催告和损害后果。",
                elements=["损害后果"],
                burden_of_proof=["主张损害的一方证明损失"],
                related_fact_ids=["2"],
            ),
        ],
        fact_ids={"1", "2"},
        case_type="建设工程施工合同纠纷",
    )

    assert len(result) == 1
    assert "待裁判的法律问题" in result[0]["description"]
    assert result[0]["related_fact_ids"] == ["1", "2"]
    assert result[0]["elements"] == ["合同义务", "履行期限", "损害后果"]


@pytest.mark.parametrize(
    "title",
    ["本案事实是什么", "双方是否存在争议", "请结合事实分析", "下一步怎么做"],
)
def test_generic_titles_are_rejected(title: str) -> None:
    with pytest.raises(IssueQualityError):
        normalize_issue_candidates([candidate(title=title)], fact_ids={"1"}, case_type="其他")


@pytest.mark.parametrize("field", ["issue_type", "elements", "burden_of_proof", "related_fact_ids"])
def test_required_quality_fields_are_rejected(field: str) -> None:
    value = candidate()
    value[field] = [] if field != "issue_type" else ""
    with pytest.raises(IssueQualityError):
        normalize_issue_candidates([value], fact_ids={"1"}, case_type="建设工程施工合同纠纷")


def test_unknown_fact_reference_is_rejected_instead_of_filtered() -> None:
    with pytest.raises(IssueQualityError):
        normalize_issue_candidates(
            [candidate(related_fact_ids=["999"])], fact_ids={"1"}, case_type="其他"
        )


def test_invalid_case_type_issue_is_rejected() -> None:
    with pytest.raises(IssueQualityError):
        normalize_issue_candidates(
            [candidate(issue_type="劳动报酬")],
            fact_ids={"1"},
            case_type="建设工程施工合同纠纷",
        )


def test_issue_count_is_limited_to_six() -> None:
    candidates = [
        candidate(title=f"是否应承担第{i}项责任", issue_type="责任成立") for i in range(8)
    ]
    result = normalize_issue_candidates(candidates, fact_ids={"1"}, case_type="其他")
    assert len(result) == 6
