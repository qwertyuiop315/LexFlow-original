"""Generate a formal, editable Word version of a legal opinion."""

from __future__ import annotations

import re
from io import BytesIO

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

SECTION_HEADING = re.compile(r"^[一二三四五六七八九十]+、")
SIGNATURE_LINE = re.compile(r"^(承办律师|律师事务所|出具日期)：")
FORMAL_ITEM = re.compile(r"^（[一二三四五六七八九十]+）")


def _set_run_font(
    run, *, chinese: str, western: str = "Times New Roman", size: int = 12, bold: bool = False
) -> None:
    run.font.name = western
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = RGBColor(0, 0, 0)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), chinese)


def _add_page_number(paragraph) -> None:
    paragraph.add_run("第 ")
    run = paragraph.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instruction = OxmlElement("w:instrText")
    instruction.set(qn("xml:space"), "preserve")
    instruction.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend((begin, instruction, separate, end))
    paragraph.add_run(" 页")
    for item in paragraph.runs:
        _set_run_font(item, chinese="宋体", size=9)
        item.font.color.rgb = RGBColor(89, 89, 89)


def render_legal_opinion_docx(*, case_title: str, content: str, report_version: int = 1) -> bytes:
    """Return an A4 Word document that follows common Chinese legal-document conventions."""

    document = Document()
    document.core_properties.title = f"关于{case_title}的法律意见书"
    document.core_properties.subject = "法律意见书"
    document.core_properties.author = "LexFlow"
    document.core_properties.keywords = "法律意见书, 律师复核"
    document.core_properties.comments = "系统辅助形成，须由承办律师复核签发。"

    section = document.sections[0]
    section.start_type = WD_SECTION.NEW_PAGE
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(2.8)
    section.right_margin = Cm(2.8)
    section.header_distance = Cm(1.25)
    section.footer_distance = Cm(1.25)

    normal = document.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(12)
    normal._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "宋体")
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    normal.paragraph_format.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.first_line_indent = Pt(24)

    header = section.header.paragraphs[0]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    header_run = header.add_run(f"法律意见书  ·  R{max(1, report_version)}")
    _set_run_font(header_run, chinese="宋体", size=9)
    header_run.font.color.rgb = RGBColor(89, 89, 89)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _add_page_number(footer)

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    first_content_line = True
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue

        paragraph = document.add_paragraph()
        fmt = paragraph.paragraph_format
        fmt.line_spacing_rule = WD_LINE_SPACING.ONE_POINT_FIVE
        fmt.space_after = Pt(0)

        if first_content_line and line.endswith("法律意见书"):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            fmt.first_line_indent = Pt(0)
            fmt.space_before = Pt(12)
            fmt.space_after = Pt(24)
            run = paragraph.add_run(line)
            _set_run_font(run, chinese="华文中宋", size=22, bold=True)
        elif SECTION_HEADING.match(line):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            fmt.first_line_indent = Pt(0)
            fmt.space_before = Pt(12)
            fmt.space_after = Pt(6)
            fmt.keep_with_next = True
            run = paragraph.add_run(line)
            _set_run_font(run, chinese="黑体", size=14, bold=True)
        elif SIGNATURE_LINE.match(line):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            fmt.first_line_indent = Pt(0)
            run = paragraph.add_run(line)
            _set_run_font(run, chinese="宋体", size=12)
        elif line.startswith("致："):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            fmt.first_line_indent = Pt(0)
            fmt.space_after = Pt(12)
            run = paragraph.add_run(line)
            _set_run_font(run, chinese="宋体", size=12)
        elif FORMAL_ITEM.match(line):
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            fmt.left_indent = Pt(24)
            fmt.first_line_indent = Pt(-24)
            run = paragraph.add_run(line)
            _set_run_font(run, chinese="宋体", size=12)
        else:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            fmt.first_line_indent = Pt(24)
            run = paragraph.add_run(line)
            _set_run_font(run, chinese="宋体", size=12)

        first_content_line = False

    output = BytesIO()
    document.save(output)
    return output.getvalue()
