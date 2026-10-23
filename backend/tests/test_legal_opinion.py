from app.services.legal_opinion import (
    build_formal_legal_opinion,
    inspect_legal_opinion,
    normalize_legal_text,
)


def test_normalizer_removes_markdown_symbols_and_bad_punctuation() -> None:
    source = "## 结论\n**应当支持**。。；\n- 补充证据。。\n◆ 风险提示"
    result = normalize_legal_text(source)
    assert "#" not in result
    assert "**" not in result
    assert "- " not in result
    assert "◆" not in result
    assert "。。" not in result
    assert "。；" not in result


def test_formal_opinion_passes_quality_gate() -> None:
    content = build_formal_legal_opinion(
        case_title="劳动争议案件",
        claimant="张三",
        respondent="某科技有限公司",
        case_summary="申请人主张违法解除。。",
        facts=["双方于2025年签订劳动合同。。", "公司随后解除合同。；"],
        issues=[{"title": "解除是否合法", "description": "需核验解除依据。"}],
        legal_basis=["《中华人民共和国劳动合同法》第四十八条"],
        analyses=[{"title": "解除是否合法", "analysis": "**现有证据不足**。。；"}],
        risk_summary="证据原件尚待核验。。",
        recommendations=["补充解除通知书。；", "核对工资流水。。"],
    )
    quality = inspect_legal_opinion(content)
    assert content.startswith("关于劳动争议案件的法律意见书")
    assert quality.score == 100
    assert quality.issues == ()
    assert "#" not in content
    assert "**" not in content
    assert "。。" not in content
    assert "。；" not in content
