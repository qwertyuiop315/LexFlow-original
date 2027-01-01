"""Recompute the frozen P16 synthetic writing scores and render a script-free local review."""

import argparse
import re
import sys
import unicodedata
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p16_writing as bench

CHECKS = {
    "structure": "结构",
    "facts": "事实",
    "citations": "引证",
    "law": "依据",
    "analysis": "分析",
    "missing": "补证",
    "risk_clear": "风险筛查",
    "complete": "完整",
}
FLAGS = {
    "unparsed_or_unexpected_text": "结构不符或有额外文字",
    "unverified_fact": "有事实未通过原文核对",
    "missing_or_unverified_law": "法律依据缺失或不匹配",
    "unverified_request": "补证材料不匹配",
    "number_in_analysis": "分析段出现数字",
    "law_in_analysis": "分析段引用法律",
    "possible_assertion": "分析段可能包含确定性断言",
    "possible_new_party": "分析段疑似引入新主体",
    "analysis_outside_constraints": "分析未满足限定写作要求",
}
HEAD = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; connect-src 'none'; object-src 'none'"><meta name="referrer" content="no-referrer"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LexFlow · 文书核对</title><style>
*{box-sizing:border-box}body{margin:0;background:#f3f4ef;color:#172f38;font:16px/1.65 system-ui,'Microsoft YaHei',sans-serif}main{max-width:1260px;margin:auto;padding:34px 3vw}header,article{border-top:4px solid #1b5e58;padding-top:16px}article{margin-top:48px}h1,h2,h3,p{margin:0 0 12px}h1{font-size:clamp(24px,4vw,38px)}h2{font-size:23px}h3{font-size:16px}small,.meta{color:#48636b;font-size:14px}small{letter-spacing:2px;font-weight:700}a{color:#095e59;text-underline-offset:3px}a:hover{background:#fff2c9}nav{display:flex;gap:18px;flex-wrap:wrap;margin-bottom:12px}.scroll{overflow:auto}table{border-collapse:collapse;white-space:nowrap;width:100%;font-size:14px;background:white}th,td{padding:7px 10px;text-align:center;border-bottom:1px solid #dce5df}th{background:#e8efe9}th:first-child,td:first-child{text-align:left;position:sticky;left:0;background:#edf2ed}.ok{color:#08635a}.bad{color:#923a17;background:#fff1e5}.checks{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0}.checks span{padding:3px 9px;border:1px solid;border-radius:5px;font-size:14px}.tips{padding:12px 16px 12px 36px;background:#fff6de}.grid{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;align-items:start}.grid section{background:white;min-width:0;padding:20px;border:1px solid #d9e0dc;border-radius:8px}ol{padding-left:32px;margin:0}li{padding:3px;overflow-wrap:anywhere}li::marker{color:#688086}.line{white-space:pre-wrap;unicode-bidi:plaintext}.source{padding:9px 10px;border-top:1px solid #e2e9e6;overflow-wrap:anywhere}.source b{margin-right:10px;color:#0d645e}.source em{font-style:normal;color:#586867;font-size:14px}li:target,.source:target{background:#ffe29a;outline:2px solid #946621}article:target h2{color:#095e59}code{font-size:12px;overflow-wrap:anywhere}footer{margin-top:32px;border-top:1px solid #becdc6;padding-top:12px} @media(max-width:770px){.grid{grid-template-columns:1fr}.grid section{padding:12px}main{padding:16px}h2{font-size:19px}}@media print{article{break-before:page}body{background:white}nav{display:none}.grid{display:block}table{font-size:9px}th,td{padding:3px}.scroll{overflow:visible}}
</style></head><body><main id="top">"""


def locate(row, text, marks):
    """Hints only. Section parsing mirrors the scorer but retains physical line numbers."""
    evidence = row["evidence"]
    gold = row["rubric"]
    headers = row["sections"]
    hints = []
    current = None
    seen = set()
    located = {}
    first = True
    for n, raw in enumerate(text.splitlines(), 1):
        line = unicodedata.normalize("NFC", raw).strip()
        if not line:
            continue
        if first:
            if line != row["title"]:
                hints.append((n, "核对文种标题"))
            first = False
        elif line in headers:
            current = headers.index(line)
            if current in located:
                hints.append((n, "重复的节标题"))
            located[current] = n
        elif current in (0, 1):
            m = bench._TAG.fullmatch(line)
            if not m or m[2] not in evidence:
                hints.append((n, "核对句末的单个有效材料编号"))
            elif m[2] not in gold["refs"]:
                hints.append((n, "引用了无关材料或将目录摘要当作事实"))
            elif m[1] != evidence[m[2]]:
                hints.append((n, "对照 " + m[2] + " 核查主体、金额、措辞与编号"))
            elif m[2] in seen:
                hints.append((n, "重复引用 " + m[2]))
            else:
                seen.add(m[2])
                if (m[2] == gold["refs"][0]) != (current == 0):
                    hints.append((n, "核对立场与事实的分节位置"))
    checks = marks["checks"]
    if not checks["structure"]:
        hints.append(
            (
                None,
                "核对标题、五节顺序和各节行数。依次为 "
                + "、".join(headers)
                + "，正文分别为 1、3、1、1、1 行。",
            )
        )
    if not checks["facts"] or not checks["citations"]:
        needed = [k for k in gold["refs"] if k not in seen]
        if needed:
            hints.append((located.get(1), "尚未完整匹配 " + "、".join(needed)))
    if not checks["analysis"]:
        hints.append(
            (
                located.get(2),
                "检查“需核实”开头、30 至 80 字、争点关系及用语 "
                + "、".join(gold["analysis_terms"]),
            )
        )
    if not checks["law"]:
        hints.append(
            (
                located.get(3),
                "逐字检查目录摘要与 [L1]"
                if "L1" in evidence
                else "没有法律材料，应写“未提供法律依据，待核。”",
            )
        )
    if not checks["missing"]:
        hints.append((located.get(4), "核对补证材料原名“" + gold["missing"] + "”"))
    if not checks["complete"]:
        hints.append((None, "未生成结束标记，检查结尾是否截断。"))
    for flag in marks["flags"]:
        if flag in {
            "number_in_analysis",
            "law_in_analysis",
            "possible_assertion",
            "possible_new_party",
        }:
            hints.append((located.get(2), FLAGS[flag]))
    return hints


def status(ok):
    return "ok" if ok else "bad"


def article(row, draft, grade, neighbors):
    uid = row["id"]
    ev = row["evidence"]
    refs = row["rubric"]["refs"]
    hints = locate(row, draft, grade)
    out = [
        f'<article id="{uid}"><nav><a href="#top">返回总览</a>{neighbors}</nav><h2>{uid} · {escape(row["title"])}　{escape(row["focus"])}</h2>',
        f'<p class="meta">{grade["chars"]} 字符　事实匹配 {grade["verified_facts"]}/4　逐行引证匹配 {grade["verified_links"]}/{grade["fact_lines"]} 行</p><div class="checks">',
    ]
    for k, label in CHECKS.items():
        ok = grade["checks"][k]
        out.append(f'<span class="{status(ok)}">{label}　{"通过" if ok else "未通过"}</span>')
    out.append("</div>")
    if hints:
        out.append('<ul class="tips">')
        for n, msg in hints[:20]:
            anchor = f'<a href="#{uid}-r{n}">第 {n} 行</a>　' if n else ""
            out.append("<li>" + anchor + escape(msg) + "</li>")
        if len(hints) > 20:
            out.append("<li>仅展示前 20 项提示，需检查完整草稿。</li>")
        out.append("</ul>")
    out.append('<div class="grid"><section><h3>生成草稿</h3><ol>')
    marked = {n for n, _ in hints}
    for n, line in enumerate(draft.splitlines(), 1):
        parts = re.split(r"(\[(?:E[1-5]|L1)\])", line)
        safe = "".join(
            f'<a href="#{uid}-{s[1:-1]}">{s}</a>' if i % 2 and s[1:-1] in ev else escape(s)
            for i, s in enumerate(parts)
        )
        out.append(
            f'<li class="line{" bad" if n in marked else ""}" id="{uid}-r{n}">{safe or "&#160;"}</li>'
        )
    out.append(
        "</ol>"
        + ("" if draft else "<p>空白答卷</p>")
        + "</section><section><h3>题面材料与标注用途</h3>"
    )
    for k, v in ev.items():
        purpose = (
            "目录摘要"
            if k == "L1"
            else "立场"
            if k == refs[0]
            else "相关事实"
            if k in refs
            else "无关材料"
        )
        out.append(
            f'<div class="source" id="{uid}-{k}"><b>{k}</b><em>{purpose}</em><br>{escape(v)}</div>'
        )
    out.append("</section></div></article>")
    return "".join(out)


def render(packet):
    report = bench.score(packet)
    tasks = bench.cases()
    rows = report["rows"]
    out = [
        HEAD,
        "<header><small>LEXFLOW　/　P16　　离线核对</small><h1>中文法律文书 · 逐篇核对</h1>",
        "<p>模型筛选与分析 · 原文编排实验</p>" if packet.get("method") else "<p>模型直接起草</p>",
        f"<p>严格通过 <b>{report['passed']} / {report['total']}</b> 篇　原文事实匹配 <b>{report['verified_facts']} / {report['facts_required']}</b> 处</p>",
        '<p class="meta">仅限虚构案例。未经过律师复核。点击题号查看草稿，点击引证编号回查材料。风险筛查通过仍需核实法律适用与论证。</p></header><div class="scroll"><table><thead><tr><th>题号</th><th>文种</th><th>整篇</th>',
    ]
    out.extend(f"<th>{label}</th>" for label in CHECKS.values())
    out.append("</tr></thead><tbody>")
    for r in rows:
        out.append(f'<tr><td><a href="#{r["id"]}">{r["id"]}</a></td><td>{escape(r["title"])}</td>')
        for v in (r["passed"], *(r["checks"][k] for k in CHECKS)):
            out.append(f'<td class="{status(v)}">{"通过" if v else "未通过"}</td>')
        out.append("</tr>")
    out.append("</tbody></table></div>")
    for i, (row, grade) in enumerate(zip(tasks, rows, strict=True)):
        neighbors = "".join(
            f'<a href="#{tasks[j]["id"]}">{label}</a>'
            for j, label in ((i - 1, "上一篇"), (i + 1, "下一篇"))
            if 0 <= j < len(tasks)
        )
        out.append(article(row, packet["drafts"][row["id"]], grade, neighbors))
    out.append(
        "<footer>草稿摘要 <code>"
        + report["run"]["drafts_sha256"]
        + "</code><br>模型摘要 <code>"
        + report["run"]["model_sha256"]
        + "</code></footer></main></body></html>"
    )
    return "".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    if args.out.suffix.lower() != ".html":
        parser.error("请指定新的 .html 文件。")
    html = render(bench.read_json(args.answers))
    with args.out.open("x", encoding="utf8", newline="\n") as out:
        out.write(html)


if __name__ == "__main__":
    main()
