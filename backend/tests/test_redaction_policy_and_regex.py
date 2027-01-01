from __future__ import annotations

from dataclasses import replace

import pytest

from app.services.redaction import (
    ENTITY_POLICIES,
    USCC_CHARS,
    USCC_WEIGHTS,
    RedactionService,
    validate_llm_candidates,
)


def valid_uscc(prefix: str) -> str:
    total = sum(
        USCC_CHARS.index(char) * weight for char, weight in zip(prefix, USCC_WEIGHTS, strict=False)
    )
    return prefix + USCC_CHARS[(31 - total % 31) % 31]


def test_first_release_entity_policy_is_complete() -> None:
    expected = {
        "自然人姓名",
        "身份证",
        "护照号码",
        "手机号",
        "邮箱",
        "微信号",
        "详细地址",
        "银行卡",
        "银行账户",
        "统一社会信用代码",
        "企业名称",
        "案号",
        "合同编号",
        "项目名称",
    }
    assert expected <= set(ENTITY_POLICIES)
    assert ENTITY_POLICIES["身份证"].risk_level == "CRITICAL"
    assert ENTITY_POLICIES["手机号"].risk_level == "HIGH"
    assert ENTITY_POLICIES["自然人姓名"].risk_level == "MEDIUM"
    assert all(ENTITY_POLICIES[item].requires_confirmation for item in expected)


def test_regex_rules_validate_and_classify_required_structured_entities() -> None:
    uscc = valid_uscc("91110000100000000")
    source = (
        "身份证11010519491231002X，手机号13800138000，邮箱lawyer@example.com，"
        "银行卡4532015112830366，银行账号62220212345678901234，"
        f"统一社会信用代码{uscc}，护照E12345678，微信号lexflow_2026，"
        "案号（2025）沪0101民初1234号，另案号(2024)京0105民终88号，合同编号LF-2026-001。"
    )
    items = RedactionService().detect(source)
    types = {item.entity_type for item in items}

    assert {
        "身份证",
        "手机号",
        "邮箱",
        "银行卡",
        "银行账户",
        "统一社会信用代码",
        "护照号码",
        "微信号",
        "案号",
        "合同编号",
    } <= types
    assert all(
        item.replacement.startswith("【") and item.replacement.endswith("】") for item in items
    )
    assert all("*" not in item.replacement for item in items)


def test_invalid_identifiers_and_ordinary_numbers_are_not_detected() -> None:
    source = "日期2025年3月1日，金额500万元，编号123456，身份证11010519490231002X，银行卡4532015112830367。"
    items = RedactionService().detect(source)
    assert not {"身份证", "银行卡", "银行账户"} & {item.entity_type for item in items}
    assert RedactionService().build_preview(source, items) == source


def test_semantic_aliases_are_stable_within_case_mapping_and_isolated_by_mapping() -> None:
    service = RedactionService()
    first = service.detect("张三提交材料。", subject_names=["张三"])
    aliases = {first[0].canonical_entity_id: first[0].replacement}
    second = service.detect("再次联系张三。", subject_names=["张三"], aliases=aliases)
    other_case = service.detect("李四提交材料。", subject_names=["李四"])

    assert first[0].replacement == second[0].replacement == "【自然人_001】"
    assert first[0].canonical_entity_id == second[0].canonical_entity_id
    assert first[0].canonical_entity_id != other_case[0].canonical_entity_id


def test_unicode_offsets_and_replacer_preserve_dates_and_amounts() -> None:
    source = "张三于2025年3月支付500万元。"
    item = RedactionService().detect(source, subject_names=["张三"])[0]
    assert source[item.start_offset : item.end_offset] == "张三"
    assert (
        RedactionService().build_preview(source, [item]) == "【自然人_001】于2025年3月支付500万元。"
    )


def test_merger_prefers_manual_then_risk_detector_and_longer_span() -> None:
    service = RedactionService()
    source = "上海远洋建设有限公司"
    automatic = service.manual_item(
        source,
        start_offset=0,
        end_offset=len(source),
        entity_type="企业名称",
        replacement="【企业_001】",
        action="consistent_alias",
        rule_code="organization_pattern",
    )
    automatic = replace(automatic, detection_method="REGEX")
    manual = service.manual_item(
        source,
        start_offset=2,
        end_offset=len(source),
        entity_type="企业名称",
        replacement="【企业_002】",
        action="consistent_alias",
    )
    assert service.resolve_overlaps([automatic, manual]) == [manual]

    shorter = replace(automatic, end_offset=len(source) - 2)
    assert service.resolve_overlaps([shorter, automatic]) == [automatic]


def test_replacer_rejects_overlaps_plaintext_and_star_masks() -> None:
    service = RedactionService()
    source = "张三电话13800138000"
    items = service.detect(source, subject_names=["张三"])
    with pytest.raises(ValueError, match="重叠"):
        service.validate(source, [items[0], replace(items[0], end_offset=items[0].end_offset + 1)])
    with pytest.raises(ValueError, match="星号"):
        service.validate(source, [replace(items[0], replacement="张**")])
    with pytest.raises(ValueError, match="原文相同"):
        service.validate(source, [replace(items[0], replacement="张三")])


def test_structured_llm_candidate_validation_filters_hallucinations_and_duplicates() -> None:
    source = "张三在上海远洋建设有限公司工作。"
    payload = {
        "entities": [
            {"text": "张三", "type": "自然人姓名", "reason": "当事人", "confidence": 0.93},
            {"text": "张三", "type": "自然人姓名", "reason": "重复", "confidence": 0.90},
            {"text": "李四", "type": "自然人姓名", "reason": "不存在", "confidence": 0.91},
            {
                "text": "上海远洋建设有限公司",
                "type": "企业名称",
                "reason": "用人单位",
                "confidence": 1.1,
            },
        ]
    }
    assert validate_llm_candidates(source, payload) == [
        {"text": "张三", "type": "自然人姓名", "reason": "当事人", "confidence": 0.93}
    ]
    with pytest.raises(ValueError):
        validate_llm_candidates(source, [])


def test_llm_enhancement_does_not_reuse_local_alias_for_another_person() -> None:
    source = "原告张三提交材料，李四另行提交说明。"
    items = RedactionService().detect_with_llm(
        source,
        {
            "entities": [
                {"text": "李四", "type": "自然人姓名", "confidence": 0.91},
            ]
        },
    )
    people = {
        source[item.start_offset : item.end_offset]: item.replacement
        for item in items
        if item.entity_type == "自然人姓名"
    }
    assert people["张三"] != people["李四"]


def test_requested_demo_text_regex_only_coverage_is_explicit() -> None:
    source = (
        "原告张三，身份证号310101199001011234，联系电话13800138000。\n"
        "被告上海远洋建设有限公司，统一社会信用代码91310000XXXXXXXXXX。\n"
        "双方于2025年3月12日签订《建设工程施工合同》，\n"
        "合同编号HT-2025-003，项目名称为浦东新区某商业中心项目。\n"
        "案件由上海市浦东新区人民法院审理，案号为\n"
        "（2025）沪0115民初12345号，争议金额为500万元。"
    )
    items = RedactionService().detect(
        source,
        subject_names=["张三", "上海远洋建设有限公司"],
    )
    detected = {(item.entity_type, source[item.start_offset : item.end_offset]) for item in items}
    assert ("自然人姓名", "张三") in detected
    assert ("身份证", "310101199001011234") in detected
    assert ("手机号", "13800138000") in detected
    assert ("企业名称", "上海远洋建设有限公司") in detected
    assert ("统一社会信用代码", "91310000XXXXXXXXXX") in detected
    assert ("合同编号", "HT-2025-003") in detected
    assert ("项目名称", "浦东新区某商业中心项目") in detected
    assert ("案号", "（2025）沪0115民初12345号") in detected
    preview = RedactionService().build_preview(source, items)
    assert "2025年3月12日" in preview
    assert "500万元" in preview


def test_legal_context_detects_people_and_companies_without_case_subject_hints() -> None:
    source = (
        "原告张三与上海远洋建设有限公司签订合同。"
        "被告北京星河科技有限公司委托代理人李四出庭。"
        "张三随后联系李四，但上海远洋建设有限公司未回复。"
    )

    items = RedactionService().detect(source)
    detected = {(item.entity_type, source[item.start_offset : item.end_offset]) for item in items}

    assert ("自然人姓名", "张三") in detected
    assert ("自然人姓名", "李四") in detected
    assert ("企业名称", "上海远洋建设有限公司") in detected
    assert ("企业名称", "北京星河科技有限公司") in detected
    preview = RedactionService().build_preview(source, items)
    assert "张三" not in preview
    assert "李四" not in preview
    assert "上海远洋建设有限公司" not in preview
    assert "北京星河科技有限公司" not in preview


def test_context_free_ordinary_chinese_words_are_not_guessed_as_people() -> None:
    source = "合同履行过程中发生争议，双方应当先行协商解决。"
    assert RedactionService().detect(source) == []


def test_substring_related_people_are_not_merged() -> None:
    source = "原告张三提交材料，证人张三丰发表证言。"
    items = RedactionService().detect(source)
    people = {
        source[item.start_offset : item.end_offset]: item.replacement
        for item in items
        if item.entity_type == "自然人姓名"
    }
    assert people["张三"] != people["张三丰"]


@pytest.mark.parametrize(
    "clause",
    [
        "合同约定违约金为30万元。",
        "合同金额人民币1,200,000.50元整，",
        "合同约定的总价款为2.5亿元；",
        "合同保证金5000元",
    ],
)
def test_contract_money_clause_preserves_amount_only(clause):
    service = RedactionService()
    source = "合同编号HT-001。" + clause + "\n合同号：沪字2026第18号。"
    assert service.build_preview(source, service.detect(source)) == (
        "合同编号【合同编号_001】。" + clause + "\n合同号：【合同编号_002】。"
    )


@pytest.mark.parametrize(
    ("label", "identifier"),
    [
        ("合同编号", "约定违约金为30万元"),
        ("合同号是", "金额300元"),
        ("合同", "HT-2027_01"),
        ("合同：", "123456"),
        ("合同", "京字2025第008号"),
        ("合同", "金额30万元-A1"),
        ("合同", "约定违约金为30万元第8号"),
        ("合同", "金额300"),
    ],
)
def test_contract_codes_remain_redacted(label, identifier):
    service = RedactionService()
    source = label + identifier + "。"
    assert service.build_preview(source, service.detect(source)) == label + "【合同编号_001】。"
