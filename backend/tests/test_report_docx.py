from __future__ import annotations

from io import BytesIO

from docx import Document

from app.services.legal_opinion import build_formal_legal_opinion
from app.services.report_docx import render_legal_opinion_docx


def _sample_opinion() -> str:
    return build_formal_legal_opinion(
        case_title="劳动合同解除争议",
        claimant="张某",
        respondent="某科技有限公司",
        case_summary="申请人主张用人单位违法解除劳动合同。",
        facts=["双方于2022年3月建立劳动关系", "用人单位于2025年5月发出解除通知"],
        issues=[{"title": "解除行为是否合法", "description": "需核验解除理由及通知程序"}],
        legal_basis=["《中华人民共和国劳动合同法》第三十九条、第四十三条"],
        analyses=[
            {
                "title": "解除行为是否合法",
                "analysis": "现有材料尚不足以证明解除理由成立，应结合规章制度、通知记录及工会程序审查。",
            }
        ],
        risk_summary="关键证据不完整可能影响责任认定。",
        recommendations=["补充调取解除通知和送达记录", "核验规章制度民主制定与公示证据"],
    )


def test_render_legal_opinion_docx_has_formal_structure() -> None:
    payload = render_legal_opinion_docx(
        case_title="劳动合同解除争议",
        content=_sample_opinion(),
        report_version=3,
    )

    assert payload.startswith(b"PK")
    document = Document(BytesIO(payload))
    texts = [paragraph.text for paragraph in document.paragraphs]
    assert texts[0] == "关于劳动合同解除争议的法律意见书"
    assert "一、声明与依据" in texts
    assert "九、保留事项" in texts
    assert "承办律师：待填写" in texts
    assert document.sections[0].header.paragraphs[0].text == "法律意见书  ·  R3"
    assert "第 " in document.sections[0].footer.paragraphs[0].text
    assert " 页" in document.sections[0].footer.paragraphs[0].text


def test_render_legal_opinion_docx_uses_a4_and_chinese_body_style() -> None:
    document = Document(
        BytesIO(
            render_legal_opinion_docx(
                case_title="劳动合同解除争议",
                content=_sample_opinion(),
            )
        )
    )

    section = document.sections[0]
    assert round(section.page_width.cm, 1) == 21.0
    assert round(section.page_height.cm, 1) == 29.7
    assert (
        document.styles["Normal"]._element.rPr.rFonts.get(
            "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}eastAsia"
        )
        == "宋体"
    )
    heading = next(
        paragraph for paragraph in document.paragraphs if paragraph.text == "一、声明与依据"
    )
    assert heading.runs[0].bold is True
    assert heading.paragraph_format.keep_with_next is True
