"""Export from a verified, adopted software review only."""

import base64
import hashlib
import json
import re
import zipfile
from html import escape
from io import BytesIO

from ..pdf_font import report_font
from ..software_p2.bundle import package


def clean(s):
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f\ufffe\uffff]", "", str(s))


def documents(parts):
    from docx import Document
    from docx.oxml.ns import qn

    doc = Document()
    doc.styles["Normal"].element.get_or_add_rPr().get_or_add_rFonts().set(
        qn("w:eastAsia"), "微软雅黑"
    )
    doc.sections[0].footer.paragraphs[
        0
    ].text = "LexFlow    /    软件作品技术比较     ·     技术复核记录"
    for heading, value in parts:
        if heading:
            doc.add_heading(clean(value), 1)
        else:
            doc.add_paragraph(clean(value))
    buf = BytesIO()
    doc.save(buf)
    return {"report.docx": buf.getvalue(), "report.pdf": printable(parts)}


def printable(parts):
    """同样的内容排成 A4 的 PDF，超出版心就换行、换页。"""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.pdfgen.canvas import Canvas

    font = report_font()
    buf = BytesIO()
    paper = Canvas(buf, pagesize=A4)
    paper.setTitle("软件作品技术比较")
    left, right, top = 48, 547, A4[1]
    y = 0  # 离页面上沿多远；0 表示还没有开始这一页

    def start_page():
        if y:
            paper.showPage()
        paper.setFont(font, 10)
        paper.setFillColorRGB(0.1, 0.4, 0.45)
        paper.drawString(left, top - 40, "LEXFLOW    /    SOFTWARE REVIEW")
        paper.drawRightString(right, top - 40, f"{paper.getPageNumber():02}")
        paper.setStrokeColorRGB(0.6, 0.8, 0.8)
        paper.line(left, top - 52, right, top - 52)

    for heading, value in parts:
        size = 15 if heading else 10
        for line in clean(value).expandtabs(4).splitlines():
            while line:
                if not y or y > (735 if heading else 770):
                    start_page()
                    y = 83
                n = 1
                while n < len(line) and stringWidth(line[: n + 1], font, size) <= right - left:
                    n += 1
                paper.setFont(font, size)
                paper.setFillColorRGB(*((0.04, 0.36, 0.4) if heading else (0.12, 0.2, 0.28)))
                paper.drawString(left, top - y, line[:n])
                line = line[n:]
                y += size + 7
        y += 6
    paper.save()
    return buf.getvalue()


def workbook(tables):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)
    for name, rows in tables.items():
        ws = book.create_sheet(name)
        ws.freeze_panes = "A2"
        ws.sheet_view.showGridLines = False
        for i, row in enumerate(rows, 1):
            for j, value in enumerate(row, 1):
                cell = ws.cell(i, j, clean(value))
                cell.data_type = "s"
                cell.font = Font(
                    name="微软雅黑",
                    size=10,
                    bold=i == 1,
                    color="FFFFFF" if i == 1 else "163446",
                )
                cell.fill = PatternFill(
                    "solid",
                    fgColor="14646A" if i == 1 else ("F0F6F7" if i % 2 == 0 else "FFFFFF"),
                )
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                if i == 1:
                    ws.column_dimensions[get_column_letter(j)].width = 21 if j == 1 else 50
            ws.row_dimensions[i].height = (
                27 if i == 1 else min(380, 24 + 15 * (max(len(str(s)) for s in row) // 22))
            )
        ws.auto_filter.ref = ws.dimensions
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def diagram(side):
    edges = side["edges"]
    nodes = side["nodes"]
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="960" height="{70 + 36 * len(edges)}" font-family="sans-serif" fill="#164459"><rect width="100%" height="100%" fill="#f0f7f7"/><text x="25" y="33">依赖方向 · {len(edges)} 条边</text>'
    ]
    for i, e in enumerate(edges):
        a, b = (escape(clean(nodes[e[k]]["label"])[:22]) for k in ("src", "dst"))
        lines.append(
            f'<g transform="translate(25,{67 + 36 * i})"><text>{a}</text><text x="390">→</text><text x="440">{b}</text><text x="830">{e["state"]}</text></g>'
        )
    return ("".join(lines) + "</svg>").encode()


def build(case, result, review):
    report = result["report"]
    cards = result["explanation"]["cards"]
    parts = [
        (1, "软件作品技术比较"),
        (
            0,
            f"案件 #{case}    证据 #{result['artifact_id']}    已采纳复核 #{review.id}",
        ),
        (0, report["reading"]),
        (0, report.get("professional", {}).get("level", "请结合定位表核对原件")),
        (0, report["advice"]),
        (1, "材料与版本"),
    ]
    tables = {
        "材料": [["角色", "文件", "SHA-256"]],
        "证据": [["编号", "观测", "支持", "限制"]],
        "定位": [["类型", "作品 A", "作品 B", "定位标识"]],
    }
    for role, p in zip(["作品 A", "作品 B", "共同上游"], report["profiles"], strict=False):
        tables["材料"].append([role, p["name"], p["sha256"]])
        parts.extend([(0, role + "   " + p["name"]), (0, p["sha256"])])
        for repo in p.get("repositories", []) or ([p["github"]] if p.get("github") else []):
            parts.append((0, repo["url"] + "/commit/" + repo["commit"]))
    for c in cards:
        tables["证据"].append([c[k] for k in ("id", "observation", "support", "limit")])
        parts.extend(
            [
                (1, c["id"] + "   观测"),
                (0, c["observation"]),
                (0, "支持    " + c["support"]),
                (0, "限制    " + c["limit"]),
            ]
        )
    ranges = report.get("professional", {}).get("expression", {})
    if ranges:
        tables["表达复核"] = [["片段", "作品 A", "作品 B", "词元数", "归一化摘要"]]
        parts.append((1, "具体表达复核 · 双侧定位"))
        for index, pair in enumerate(ranges["pairs"], 1):
            places = [
                f"{path}  L{start}–{end}"
                for (path, start), end in zip(
                    (pair["left"], pair["right"]), pair["ends"], strict=False
                )
            ]
            tables["表达复核"].append([index, *places, pair["tokens"], pair["fingerprint"]])
            parts.append((0, f"{index}. {places[0]} ↔ {places[1]}  ·  {pair['tokens']} 词元"))
        if not ranges["pairs"]:
            parts.append((0, "本次范围内无可列示片段，请核对索引覆盖。"))
    if aligned := ranges.get("alignment"):
        labels = {
            "match": "保留",
            "insert": "插入",
            "delete": "删除",
            "change": "改写",
            "move": "移动",
            "uncovered": "未覆盖",
        }
        tables["改写定位"] = [["片段", "类型", "作品 A", "作品 B", "保留词元", "片段摘要"]]
        parts.append((1, "改写定位 · 仅保留部分计入对应数量"))
        for index, pair in enumerate(aligned["pairs"], 1):
            names = [pair[k][0] for k in ("left", "right")]
            parts.append(
                (
                    0,
                    f"{index}. {names[0]} L{pair['left'][1]}–{pair['ends'][0]} ↔ "
                    f"{names[1]} L{pair['right'][1]}–{pair['ends'][1]} · 保留 {pair['tokens']} 词元",
                )
            )
            for edit in pair["edits"]:
                places = []
                for name, side in zip(names, ("left", "right"), strict=True):
                    span = edit[side]
                    places.append(
                        f"{name} L{span['lines'][0]}–{span['lines'][1]} [{span['bytes'][0]}, {span['bytes'][1]})"
                        if span
                        else "—"
                    )
                count = edit["left"]["tokens"] if edit["kind"] == "match" else 0
                tables["改写定位"].append(
                    [index, labels[edit["kind"]], *places, count, pair["fingerprint"]]
                )
    for pairs in [report["pairs"], report.get("ir_pairs", [])] + [
        report.get(k, {}).get("pairs", [])
        for k in ("lineage", "professional", "architecture", "refactoring", "semantic")
    ]:
        for p in pairs:
            tables["定位"].append(
                [
                    p.get("kind", "词元"),
                    *(f"{path}  L{line}" for path, line in (p["left"], p["right"])),
                    p["fingerprint"],
                ]
            )
    attachments = {}
    if "attribution" in report:
        from ..software_attribution.exports import extend

        attachments = extend(report, parts, tables)
    parts.extend(
        [
            (1, "方法与限制"),
            (0, report["limits"]),
            (1, "人工复核与校验"),
            (0, f"{review.reviewer}    {review.reviewed_at}"),
            (0, review.note or "未填写意见"),
            (0, "报告 SHA-256    " + report["sha256"]),
            (0, "解释 SHA-256    " + result["explanation"]["sha256"]),
        ]
    )
    files = documents(parts)
    files.update(attachments)
    files["evidence.xlsx"] = workbook(tables)
    record = {k: v for k, v in result.items() if k != "report"}
    record.update(
        case_id=case,
        reviewer=review.reviewer,
        reviewed_at=str(review.reviewed_at),
        report_sha256=report["sha256"],
    )
    for name, data in [
        ("report", report),
        ("review", record),
        ("profiles", report["profiles"]),
        ("history", report.get("archaeology", {"status": "未启用"})),
    ]:
        files[name + ".json"] = json.dumps(data, ensure_ascii=False, indent=2).encode()
    for role, side in zip("AB", report.get("architecture", {}).get("sides", []), strict=False):
        files[f"architecture-{role}.svg"] = diagram(side)
    files["verification.zip"] = base64.b64decode(package(report)["archive"])
    files["manifest.sha256"] = "".join(
        f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k, v in files.items()
    ).encode()
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for k, v in files.items():
            z.writestr(k, v)
    return {
        "archive": base64.b64encode(buf.getvalue()).decode(),
        "sha256": hashlib.sha256(buf.getvalue()).hexdigest(),
    }
