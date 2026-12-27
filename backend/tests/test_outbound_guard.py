"""外发检查：脱敏后的占位符要放行，真实号码换什么写法都要拦下。"""

from __future__ import annotations

import pytest

from app.services.case_retrieval.errors import CaseRetrievalError
from app.services.case_retrieval.privacy import guarded_payload as guard_case_search
from app.services.case_retrieval.schemas import CaseSearchRequest
from app.services.legal_research.errors import LegalResearchError
from app.services.legal_research.privacy import guarded_payload as guard_law_search
from app.services.legal_research.schemas import LegalSearchRequest
from app.services.outbound_guard import exposed_identifiers
from app.services.redaction import ENTITY_POLICIES, RedactionService

SAFE_TEXTS = [
    "联系电话【手机号_001】",
    "身份证号：【身份证号_001】，银行卡号 【银行卡_002】",
    "【手机号_001】的机主称未收到退款",
    "对方要求提供手机号和身份证后才肯退款",
    "手机号 2025-01-02 登记，次日注销",
    "账户 500000 元已转出",
    "2025 年 9 月 15 日签订合同，金额 12000 元",
]

EXPOSED_TEXTS = [
    ("身份证号 310101199001011234", "身份证号"),
    ("身份证310101199001011234", "身份证号"),
    ("打给 13800000000 核实", "手机号"),
    ("打给 138 0000 0000 核实", "手机号"),
    ("打给 138-0000-0000 核实", "手机号"),
    ("打给 １３８００００００００ 核实", "手机号"),
    ("联系电话：010-88886666", "带标签的号码"),
    ("手机号 138****0000", "带标签的号码"),
    ("银行账号 6222 0000 0000 0000 000", "银行账号"),
    ("【13800000000_001】", "手机号"),
    ("【手机号_001】另一个号码 13900000000", "手机号"),
]


@pytest.mark.parametrize("text", SAFE_TEXTS)
def test_redacted_text_is_not_mistaken_for_a_real_identifier(text: str) -> None:
    assert exposed_identifiers([text]) == []
    guard_case_search(CaseSearchRequest(abstract_facts=[text]))
    guard_law_search(
        LegalSearchRequest(
            case_type="合同纠纷",
            issue_title="退款义务",
            abstract_facts=[text],
            confirmed_terms=["退款"],
        )
    )


@pytest.mark.parametrize(("text", "kind"), EXPOSED_TEXTS)
def test_real_identifiers_are_blocked_in_both_searches(text: str, kind: str) -> None:
    assert kind in exposed_identifiers([text])
    with pytest.raises(CaseRetrievalError) as case_error:
        guard_case_search(CaseSearchRequest(abstract_facts=[text]))
    with pytest.raises(LegalResearchError) as law_error:
        guard_law_search(
            LegalSearchRequest(
                case_type="合同纠纷",
                issue_title="退款义务",
                abstract_facts=[text],
                confirmed_terms=["退款"],
            )
        )
    for error in (case_error.value, law_error.value):
        assert error.status_code == 422
        assert error.details["violations"] == ["high_risk_identifier_pattern"]
        assert kind in error.details["identifier_kinds"]
        # 报错信息会写进日志，不能把号码再带出去。
        assert text not in str(error.details)


def test_every_placeholder_the_redactor_can_produce_passes() -> None:
    service = RedactionService()
    aliases = [service.create_alias(entity_type, []) for entity_type in ENTITY_POLICIES]
    assert exposed_identifiers([f"手机号{alias}" for alias in aliases]) == []


def test_redactor_output_goes_through_the_guard() -> None:
    source = "租客电话 13800000000，身份证 11010519491231002X，已多次催要押金。"
    service = RedactionService()
    redacted = service.apply(source, service.detect(source, subject_names=[], aliases={}))
    assert "13800000000" not in redacted
    assert exposed_identifiers([source])
    assert exposed_identifiers([redacted]) == []


def test_labels_and_numbers_in_different_items_are_not_joined() -> None:
    assert exposed_identifiers(["争议涉及对方手机号", "2025 0101 起计算 90 日"]) == []
