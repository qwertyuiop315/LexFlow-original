"""Self-contained post-evaluation comparison; never distribute to blind reviewers."""

import argparse
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import read_json
from scripts import p17_bench, p17_grade

HEAD = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'"><title>P17 争议材料复盘</title><style>
*{box-sizing:border-box} body{max-width:950px;margin:auto;padding:24px 14px;color:#152c42;background:#f1f5f8;font:16px/1.7 system-ui,sans-serif} article,header{background:white;padding:clamp(12px,3vw,30px);border-radius:16px;margin-bottom:20px;border:1px solid #dae4ea} h1,h2{line-height:1.4;margin:10px 0 16px} h1{font-size:26px} h2{font-size:19px} table{width:100%;border-collapse:collapse;text-align:left;font-size:clamp(13px,2vw,16px)}td,th{border-bottom:1px solid #dde6eb;padding:9px 3px}nav{display:flex;gap:7px;flex-wrap:wrap;margin-top:18px}nav a{border-radius:6px;padding:5px 10px;text-decoration:none}.ok{color:#06594e;background:#e3f7ef}.no{color:#873b14;background:#fff0df}small,a{color:#446581}section{border-top:1px solid #dae4ea;padding:10px 0}span{display:inline-block;padding:1px 7px;margin:3px 5px 1px 0;border-radius:5px;font-size:14px}footer{font-size:14px;margin-top:16px}p{margin:6px 0}</style><header id="top"><small>LEXFLOW　/　P17　　离线复盘</small><h1>支持、反驳，还是无关？</h1><p>18 个虚构争议，每题 5 条材料。页面含项目标注，不用于盲审。未经过律师审阅。</p>"""


def render(batch, single):
    if batch["model"] != single["model"]:
        raise ValueError("请使用同一模型。")
    before, after = p17_grade.grade(batch), p17_grade.grade(single)
    stats = before["results"] | after["results"]
    parts = [
        HEAD,
        "<table><tr><th>分类方式</th><th>严格通过</th><th>双侧全对</th><th>正确拒答</th></tr>",
    ]
    for key, name in [
        ("forward", "原顺序"),
        ("reverse", "倒序"),
        ("consensus", "两次一致才答"),
        ("individual", "逐条判断"),
    ]:
        r = stats[key]
        parts.append(
            f"<tr><td>{name}</td><td>{r['passed']}/18</td><td>{r['answerable_passed']}/12</td><td>{r['correct_abstentions']}/6</td></tr>"
        )
    parts.append(
        f"<p>倒序后有 {before['changed']} 题的逐条分类发生变化。下方题号按逐条判断的整题成绩标色。任一方向材料不足时，最终答案清空两侧。</p><nav>"
    )
    rows = stats["individual"]["rows"]
    for i, r in enumerate(rows, 1):
        parts.append(
            f'<a href="#q{i}" class="{"ok" if r["passed"] else "no"}">{i:02d} {"✓" if r["passed"] else "×"}</a>'
        )
    parts.append("</nav></header>")
    names = {"正": "支持", "反": "反驳", "无": "其他"}
    for n, (case, r) in enumerate(zip(p17_bench.cases(), rows, strict=True)):
        gold = case["rubric"]
        parts.append(
            f'<article id="q{n + 1}"><small>第 {n + 1} 题　·　{"应拒答" if gold["abstain"] else "双侧有材料"}　·　逐条法{"通过" if r["passed"] else "未通过"}</small><h2>{escape(case["focus"])}</h2>'
        )
        a, b = batch["labels"][2 * n : 2 * n + 2]
        for j in range(5):
            k = f"E{j + 1}"
            target = "正" if k in gold["support"] else "反" if k in gold["oppose"] else "无"
            c = single["labels"][5 * n + j].translate(str.maketrans("ABC", "正反无"))
            parts.append(
                f"<section><b>{k}</b>　{escape(case['evidence'][k])}<br><span>标注 · {names[target]}</span>"
            )
            for label, x in [("原序", a[j]), ("倒序", b[4 - j]), ("逐条", c)]:
                parts.append(
                    f'<span class="{"ok" if x == target else "no"}">{label} · {names[x]}</span>'
                )
            parts.append("</section>")
        details = "　".join(
            label + " " + "、".join(r[k])
            for k, label in [("distractors", "误选"), ("missed", "漏选"), ("reversed", "方向颠倒")]
            if r[k]
        )
        parts.append(
            f'<footer>逐条法{"拒答" if r["abstained"] else "作答"}　{escape(details)}　<a href="#top">回到题号</a></footer></article>'
        )
    return "".join(parts) + "</html>"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ("batch", "single", "out"):
        parser.add_argument("--" + k, type=Path, required=True)
    args = parser.parse_args()
    html = render(read_json(args.batch), read_json(args.single))
    with args.out.open("x", encoding="utf8", newline="\n") as dest:
        dest.write(html)
