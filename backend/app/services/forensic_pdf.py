"""Printable Chinese report built from a saved server inference record."""

from __future__ import annotations

import html
import threading
from io import BytesIO
from pathlib import Path

_font_lock = threading.Lock()


def render_forensic_pdf(run) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import (
        CondPageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    with _font_lock:
        if "LexFlowCJK" not in pdfmetrics.getRegisteredFontNames():
            font_path = Path("C:/Windows/Fonts/simsun.ttc")
            if font_path.is_file():
                pdfmetrics.registerFont(TTFont("LexFlowCJK", str(font_path), subfontIndex=0))
            else:
                pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        font = (
            "LexFlowCJK" if "LexFlowCJK" in pdfmetrics.getRegisteredFontNames() else "STSong-Light"
        )
    green, ink, muted = (
        colors.HexColor("#285f4b"),
        colors.HexColor("#24382d"),
        colors.HexColor("#65766b"),
    )
    body = ParagraphStyle(
        "body", fontName=font, fontSize=9, leading=15, textColor=ink, wordWrap="CJK", spaceAfter=6
    )
    heading = ParagraphStyle(
        "heading",
        parent=body,
        fontSize=13,
        leading=19,
        textColor=green,
        spaceBefore=15,
        spaceAfter=9,
        keepWithNext=True,
    )
    title = ParagraphStyle(
        "title", parent=body, fontSize=21, leading=30, textColor=green, spaceAfter=12
    )
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=12, textColor=muted)

    def p(value, style=body):
        return Paragraph(html.escape(str(value)).replace("\n", "<br/>"), style)

    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        topMargin=19 * mm,
        bottomMargin=18 * mm,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        title="LexFlow 内容检测与复核记录",
        author="LexFlow 本地工作台",
    )
    story = [
        p("内容检测与复核记录", title),
        p("LexFlow  |  本地模型推理  |  原件与检测结果保留", small),
        Spacer(1, 8 * mm),
    ]
    summary = run.get("summary", {})
    metadata = [
        [p("待检文件", small), p(run["filename"])],
        [p("记录编号", small), p(run["id"])],
        [p("检测时间 (UTC)", small), p(run["created"])],
        [
            p("记录状态", small),
            p("检测完成，待结合人工复核" if run["state"] == "complete" else run["state"]),
        ],
        [p("原件大小", small), p(f"{run['size']:,} 字节")],
        [p("媒体时长", small), p(f"{run.get('duration', 0):.3f} 秒")],
    ]
    table = Table(metadata, colWidths=[34 * mm, 139 * mm], hAlign="LEFT")
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#edf3ef")),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#dde5df")),
            ]
        )
    )
    story += [
        table,
        p("一、检测线索", heading),
        p(summary.get("title", run.get("error", "未完成"))),
    ]
    median = summary.get("median")
    story += [
        p(
            f"模型分数中位数：{'无有效检测分数' if median is None else format(median, '.6f')}。高分 {summary.get('high', 0)} 个；低分 {summary.get('low', 0)} 个；不确定 {summary.get('uncertain', 0)} 个。"
        )
    ]
    if run["kind"] == "audio" and summary:
        story += [
            p(
                f"有效片段覆盖原音轨 {summary.get('coverage', 0):.1%}；排除 {summary.get('excluded', 0)} 个窗口。窗口可能重叠，片段数不能作为音频比例。"
            )
        ]
    story += [
        p(
            "展示区间：低分 <= 0.2，高分 >= 0.8。此区间未经业务校准，分数不是 AI 含量或真实性概率。",
            small,
        ),
        p("二、方法与检测范围", heading),
    ]
    if run["kind"] == "audio":
        story += [
            p(
                "本机 FFmpeg 解码为单声道 16 kHz PCM。Silero VAD 筛选语音；AASIST 对 64600 个采样点的窗口推理，步长 32300。短片段按上游评估方法重复补齐，不进行音量归一化。"
            ),
            p(
                "窗口语音占比不足 20%、RMS 低于 0.001 或削波超过 5% 时排除。汇总采用有效窗口分数中位数；覆盖不足一半或没有有效分数时不形成检测结论。",
                small,
            ),
        ]
    else:
        sampling = run.get("sampling", {})
        story += [
            p(
                f"检测模型：{run.get('model', {}).get('name', '')}；采样方法：{sampling.get('strategy', '')}；解码器：{sampling.get('decoder', '')}；采样 {sampling.get('requested', 0)} 个，有效 {len(run.get('frames', []))} 个，排除 {len(run.get('excluded_samples', []))} 个。"
            )
        ]
    for text in run.get("limitations", []):
        story.append(p("• " + text))
    story += [p("三、分段 / 采样记录", heading)]
    if run.get("segments"):
        rows = [
            [
                p(label, small)
                for label in [
                    "时间段 (秒)",
                    "模型分数",
                    "语音占比",
                    "信号 / 排除原因",
                    "PCM 哈希前 12 位",
                ]
            ]
        ]
        rows += [
            [
                p(f"{s['start']:.3f} - {s['end']:.3f}", small),
                p("无有效分数" if s["score"] is None else f"{s['score']:.6f}", small),
                p(f"{s['speech_fraction']:.1%}", small),
                p(
                    s["excluded_reason"]
                    or ("短片段重复补齐" if s["repeated_padding"] else "有效窗口"),
                    small,
                ),
                p(s["pcm_sha256"][:12], small),
            ]
            for s in run["segments"]
        ]
        widths = [32 * mm, 27 * mm, 22 * mm, 55 * mm, 37 * mm]
    else:
        rows = [[p(label, small) for label in ["时间 (秒)", "模型分数", "推理输入帧 SHA-256"]]]
        rows += [
            [
                p(f"{f['time']:.3f}", small),
                p(f"{f['synthetic_score']:.6f}", small),
                p(f["frame_sha256"], small),
            ]
            for f in run.get("frames", [])
        ]
        widths = [28 * mm, 28 * mm, 117 * mm]
    if len(rows) > 1:
        table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#edf3ef")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#dde5df")),
                ]
            )
        )
        story += [
            table,
            p("完整分段哈希、质量数据和模型输入参数保存在证据包的 result.json 中。", small),
        ]
    else:
        story += [p("没有符合检测范围的有效采样。")]
    for item in run.get("excluded_samples", []):
        story.append(p(f"排除 {item['time']:.3f} 秒：{item['reason']}", small))
    story += [CondPageBreak(65 * mm), p("四、人工复核", heading)]
    story.append(p("复核历史 SHA-256：" + run.get("review_history_sha256", ""), small))
    decisions = {
        "confirmed": "确认线索记录",
        "needs_more": "需补充材料",
        "rejected": "不采纳检测线索",
    }
    for review in run.get("reviews", []):
        story += [
            p(
                f"{review['reviewer']} | {decisions.get(review['decision'], review['decision'])} | {review['created']}"
            ),
            p(review["note"]),
        ]
    if not run.get("reviews"):
        story.append(
            p("尚未人工复核。应核查原始材料、来源记录和检测片段，说明采纳或不采纳线索的理由。")
        )
    story += [
        p("五、完整性与模型来源", heading),
        p("原件 SHA-256：" + run["source_sha256"], small),
        p("结果 SHA-256：" + run["result_sha256"], small),
    ]
    for key in ["model", "vad_model", "face_model"]:
        if key in run:
            model = run[key]
            story += [
                p(model["name"]),
                p("版本：" + model["revision"], small),
                p("权重 SHA-256：" + model["sha256"], small),
                p("来源：" + model["source"], small),
                p("许可：" + model["license"], small),
            ]
    story += [
        Spacer(1, 5 * mm),
        p("本记录整理本地模型输出和人工复核意见，用于证据线索分析，不作为司法鉴定意见。", small),
    ]

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont(font, 8)
        canvas.setFillColor(muted)
        canvas.drawString(18 * mm, 10 * mm, "LexFlow · 本地内容检测记录")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"第 {doc.page} 页")
        canvas.restoreState()

    document.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
