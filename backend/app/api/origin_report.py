"""Standalone, printable report. No scripts, remote assets or embedded originals."""

from html import escape


def render(report):
    def text(value):
        return escape(str(value if value is not None else "不可评估"))

    def table(labels, rows):
        return (
            "<table><thead><tr>"
            + "".join(f"<th>{text(x)}</th>" for x in labels)
            + "</tr></thead><tbody>"
            + "".join(
                "<tr>" + "".join(f"<td>{text(x)}</td>" for x in row) + "</tr>"
                for row in rows
            )
            + "</tbody></table>"
        )

    record = report.get("record")
    coverage = report.get("coverage")
    card = report["card"]
    title = {
        "code": "源码",
        "text": "文本",
        "image": "图片",
        "video": "视频",
        "audio": "音频",
    }.get(report.get("kind"), "图片")
    html = [
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'"><title>LexFlow · 来源核验记录</title><style>body{max-width:940px;margin:4% auto;padding:20px;color:#183931;font:15px/1.7 system-ui,sans-serif;overflow-wrap:anywhere}h1{border-bottom:3px solid #185749}h2{margin-top:30px;font-size:19px}table{border-collapse:collapse;width:100%;table-layout:fixed;font-size:13px}th,td{padding:9px;text-align:left;border:1px solid #cddad6}th,aside{background:#eef6f3}aside{padding:14px}tr{break-inside:avoid}code{font-size:12px}@media print{@page{margin:14mm}body{margin:0;padding:0}h2{break-after:avoid}}</style><body>""",
        f"<b>LexFlow · 技术复核</b><h1>{title}生成来源分析</h1>",
        "<aside>",
    ]
    for key, label in [
        ("observation", "观测"),
        ("support", "支持范围"),
        ("alternative", "其他解释"),
        ("limit", "不能判断"),
        ("next", "补证建议"),
    ]:
        if key in card:
            html.append(f"<div><b>{label}　</b>{text(card[key])}</div>")
    html.append("</aside>")
    if doc := report.get("document"):
        if report["kind"] == "code":
            html.append(
                "<p>整份源码实验分数 "
                + text(doc.get("file_score"))
                + "。函数级误报较多，已关闭局部评分。</p>"
            )
        html.append(
            f"<h2>{text(doc['filename'])} · 实验性复核</h2><p>{text(doc['parser'])} · {doc['lines']} 行 · {doc['functions']} 个函数 · {doc['eligible']} 个单元在拒判区间外</p>"
        )
        html.append(
            "<p>0.2 至 0.8 之间拒判。高分和低分都需要原始记录佐证。未验证段落和函数级准确率。</p>"
        )
        html.append(
            table(
                ["位置", "行号", "实验分数", "线索及拒判原因", "规范化片段 SHA-256"],
                [
                    (
                        u["label"],
                        f"{u['start']}–{u['end']}",
                        u["score"],
                        " · ".join(filter(None, [*u["tags"], u["reason"]])),
                        u["sha256"],
                    )
                    for u in doc["units"]
                ],
            )
        )
        html.append("<p>实验模型 SHA-256 " + text(doc["model_sha256"]) + "</p>")
    else:
        for key, label in [
            ("credentials", "来源凭证"),
            ("metadata", "文件元数据与其他线索"),
        ]:
            html.append("<h2>" + label + "</h2>")
            rows = []
            for s in report.get(key, []):
                state = {
                    "trusted": "通过 · 签名者受信任",
                    "valid_untrusted": "通过 · 签名者未获信任",
                    "valid": "通过 · 信任未知",
                    "invalid": "异常 · 信任未确认",
                }.get(s["validation"], "无验证结论")
                rows.append(
                    [
                        "历史素材" if s["ingredient"] else "当前文件",
                        s["source"],
                        s.get("field") or "—",
                        "声明" if s["kind"] == "declaration" else "启发式",
                        state,
                        " · ".join(
                            filter(
                                None, [s.get("tool"), s.get("model"), s["description"]]
                            )
                        ),
                    ]
                )
            html.append(
                table(["对象", "来源", "字段", "性质", "验证", "内容"], rows)
                if rows
                else "没有可报告的字段，不能据此排除生成或编辑。"
            )
        for pair in report.get("software") or []:
            html.append("<div>" + text(" · ".join(map(str, pair))) + "</div>")
        html.append("<h2>本地模型与定位</h2>")
        if record:
            html.append(
                f"<p>{text(record['summary']['title'])} · {coverage['valid']} / {coverage['total']} 个有效采样 · 生成覆盖率不可评估</p>"
            )
            if coverage["time_coverage"] is not None:
                html.append(
                    f"有效时长 {coverage['seconds']} / {record['duration']} 秒（区间并集占 {coverage['time_coverage']:.2%}）"
                )
            html.append("<p>" + text(coverage["gap"]) + "</p>")
            html.append(
                table(
                    ["模型", "版本", "SHA-256"],
                    [
                        (m.get("name"), m.get("revision"), m.get("sha256"))
                        for m in [
                            record["model"],
                            *record["model"].get("components", []),
                        ]
                    ],
                )
            )
            for c in coverage["conflicts"]:
                html.append(
                    f"<p>优先复核　{text(c['start'])}{' 至 ' + text(c['end']) if 'end' in c else ''} 秒 · {text(c['reason'])}</p>"
                )
            rows = []
            for p in record["points"]:
                pos = f"{p['start']:.4f} s" + (
                    f" – {p['end']:.4f} s"
                    if "end" in p
                    else f" · 帧 {p.get('index', '—')}"
                )
                rows.append(
                    [
                        pos,
                        " / ".join(f"{k} {v}" for k, v in p["scores"].items())
                        or "排除",
                        p.get("reason")
                        or ("重复填充" if p.get("padded") else p["band"]),
                        p.get("sha256"),
                        p.get("input_sha256"),
                    ]
                )
            html.append(
                table(
                    [
                        "位置",
                        "原始分数",
                        "分组或原因",
                        "采样 SHA-256",
                        "模型输入 SHA-256",
                    ],
                    rows,
                )
            )
            for item in record["limitations"]:
                html.append("<p>" + text(item) + "</p>")
            html.append(
                f"<p>原记录 {text(record['id'])} · {text(record['created'])}<br>检测结果 SHA-256 <code>{text(record['result_sha256'])}</code></p>"
            )
        else:
            html.append("未引用模型记录。生成比例不可评估。")
    html.append(
        f"<h2>核验信息</h2><p>{text(report.get('analyzed_at', ''))} · {text(report['engine'])} · {text(report['elapsed_ms'])} ms · 任务 {text(report['run_id'])}</p>"
    )
    for key, label in [
        ("source", "原件"),
        ("engine", "引擎"),
        ("raw", "原始输出"),
        ("result", "核验结果"),
    ]:
        html.append(
            f"<div>{label} SHA-256　<code>{text(report.get(key + '_sha256'))}</code></div>"
        )
    if remote := report.get("remote"):
        result = remote["result"]
        target = remote["target"]
        html.extend(
            [
                "<h2>版本 2 · 授权片段复核</h2>",
                table(
                    ["接收方", "自然行", "字符数", "模型", "原始分数"],
                    [
                        [
                            target["recipient"],
                            f"{remote['first']}–{remote['last']}",
                            remote["characters"],
                            result["model"],
                            result["score"],
                        ]
                    ],
                ),
                "<aside>片段分数仅供复核，不代表全文 AI 占比。不同分数不合并，同模型重复测量不构成独立佐证。"
                + ("服务商提示置信度较低。" if result["low_confidence"] else "")
                + "</aside>",
                table(
                    ["核验项", "记录"],
                    [
                        ["接收地址", target["endpoint"]],
                        ["保留说明", target["retention"]],
                        ["片段 SHA-256", remote["excerpt_sha256"]],
                        ["响应 SHA-256", result["response_sha256"]],
                        ["本地版本 SHA-256", report["previous_sha256"]],
                    ],
                ),
            ]
        )
    return "".join(html) + "</body></html>"
