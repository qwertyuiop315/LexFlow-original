"""Printable and editable exports from a source-verified saved legal record."""

import html
import re
import threading
from io import BytesIO
from pathlib import Path

_font_lock = threading.Lock()


def render_pdf(report):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    with _font_lock:
        if "LegalKai" not in pdfmetrics.getRegisteredFontNames():
            path = Path("C:/Windows/Fonts/simkai.ttf")
            if path.is_file():
                pdfmetrics.registerFont(TTFont("LegalKai", str(path)))
            else:
                pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        font = "LegalKai" if "LegalKai" in pdfmetrics.getRegisteredFontNames() else "STSong-Light"
        if "LegalTimes" not in pdfmetrics.getRegisteredFontNames():
            western = Path("C:/Windows/Fonts/times.ttf")
            if western.is_file():
                pdfmetrics.registerFont(TTFont("LegalTimes", str(western)))
        latin = (
            "LegalTimes" if "LegalTimes" in pdfmetrics.getRegisteredFontNames() else "Times-Roman"
        )
    body = ParagraphStyle(
        "legal-body", fontName=font, fontSize=11, leading=18, wordWrap="CJK", spaceAfter=8
    )
    title = ParagraphStyle("legal-title", parent=body, fontSize=20, leading=28, spaceAfter=16)
    heading = ParagraphStyle(
        "legal-section",
        parent=body,
        fontSize=14,
        leading=21,
        spaceBefore=14,
        spaceAfter=8,
        keepWithNext=True,
    )

    def paragraph(value, style=body):
        parts = re.split(r"([\x20-\x7e]+)", value.replace("↔", "对应"))
        markup = "".join(
            f'<font name="{latin}">{html.escape(part)}</font>'
            if part and all(32 <= ord(char) <= 126 for char in part)
            else html.escape(part)
            for part in parts
        )
        return Paragraph(markup.replace("\n", "<br/>"), style)

    story = [
        paragraph(report["title"], title),
        paragraph("事项：" + report["matter_title"]),
        paragraph("形成时间（UTC）：" + report["created_at"]),
    ]
    for section in report["sections"]:
        story.append(paragraph(section["title"], heading))
        story.extend(paragraph(item) for item in section["items"])
    story += [Spacer(1, 5 * mm), paragraph("记录内容 SHA-256（JSON）：" + report["sha256"])]
    buffer = BytesIO()

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(font, 9)
        canvas.drawString(22 * mm, 12 * mm, "LexFlow · " + report["title"])
        canvas.drawRightString(A4[0] - 22 * mm, 12 * mm, f"第 {document.page} 页")
        canvas.restoreState()

    SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=22 * mm,
        rightMargin=22 * mm,
        topMargin=22 * mm,
        bottomMargin=22 * mm,
        title=report["title"],
        author="LexFlow",
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()


def render_docx(report):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    document = Document()
    section = document.sections[0]
    section.page_width = Cm(21)
    section.page_height = Cm(29.7)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Cm(
        2.2
    )
    for name in ["Normal", "Title", "Heading 1"]:
        style = document.styles[name]
        style.font.name = "Times New Roman"
        style.font.color.rgb = RGBColor(0, 0, 0)
        style._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), "楷体")
        style.paragraph_format.space_after = Pt(8)
        style.paragraph_format.line_spacing = 1.4
    document.styles["Normal"].font.size = Pt(11)
    document.styles["Title"].font.size = Pt(20)
    document.styles["Heading 1"].font.size = Pt(14)
    document.styles["Heading 1"].paragraph_format.keep_with_next = True
    document.add_paragraph(report["title"], "Title")
    document.add_paragraph("事项：" + report["matter_title"])
    document.add_paragraph("形成时间（UTC）：" + report["created_at"])
    for item in report["sections"]:
        document.add_heading(item["title"], level=1)
        for text in item["items"]:
            document.add_paragraph(text)
    document.add_paragraph("记录内容 SHA-256（JSON）：" + report["sha256"])
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("LexFlow · " + report["title"])
    document.core_properties.title = report["title"]
    document.core_properties.author = "LexFlow"
    buffer = BytesIO()
    document.save(buffer)
    return buffer.getvalue()
