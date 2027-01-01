"""Render the scored P17 and P18 cases without network assets."""

import argparse
import sys
from html import escape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p18_eval as ev

STYLE = """body{margin:0 auto;background:#f5f4ef;color:#183b43;font:16px/1.65 system-ui;max-width:940px;padding:24px}article,header{background:white;border-radius:14px;padding:clamp(16px,4vw,36px);margin:18px 0}h1,h2{line-height:1.4}header{background:#123c44;color:white}small,footer{color:#53707a}a{color:#116755}section{padding:12px 0;border-top:1px solid #deded9}b{margin-right:10px}nav{display:flex;flex-wrap:wrap;gap:7px}nav a{background:white;padding:6px 10px;border-radius:6px}a.loss,strong{color:#b13927}span{font-size:14px;display:block}footer{padding-top:12px}h3{font-size:16px;color:#976324}summary{cursor:pointer}"""


def page(run):
    report = ev.grade(run)
    parts = [
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>正反材料复盘</title><style>'
        + STYLE
        + '</style><body id="top"><header>LEXFLOW　/　P18　　合成题 · 未经律师盲审<h1>正反材料的取舍</h1>下表依次列出逐条判断、双序规则过滤、再加学习排序的整题正确数。'
    ]
    loss = set()
    for name, group in report["results"].items():
        values = " → ".join(str(group[m]["passed"]) for m in ("single", "rules", "ranked"))
        parts.append(f"<p>{name.upper()}　{values}　／ 共 {group['rules']['total']} 题</p>")
        loss.update(report["gate"]["failures"].get(name, {}).get("lost", []))
    parts.append(
        ("已拦截排序候选" if report["gate"]["status"] == "blocked" else "等待人工复核")
        + "。仅供内部评测。</header>红色编号表示规则答对、排序后答错。点击编号查看材料。<nav>"
    )
    rows = ev.old.cases() + ev.split(ev.new.cases())[1]
    for i, r in enumerate(rows, 1):
        style = "loss" if r["id"] in loss else "normal"
        parts.append(f'<a class="{style}" href="#q{i}">{i:02}</a>')
    parts.append("</nav>")

    def show(a):
        return (
            "材料不足"
            if a["abstain"]
            else "支持 " + "、".join(a["support"]) + "　反驳 " + "、".join(a["oppose"])
        )

    for i, r in enumerate(rows, 1):
        uid = r["id"]
        ref = ev.old.key(r)
        parts.append(
            f'<article id="q{i}"><small>{i:02}　/　{escape(uid)}</small><h2>{escape(r.get("focus") or r["question"])}</h2><h3>参考　{show(ref)}</h3>'
        )
        for title, m in [("逐条", "single"), ("规则", "rules"), ("排序", "ranked")]:
            a = report["answers"][m][uid]
            tag = "strong" if a != ref else "div"
            parts.append(f"<{tag}>{title}　{show(a)}</{tag}>")
        parts.append("<p>下列两次投票已还原原编号。分值仅用于筛选，非置信度。</p>")
        for k, t in report["trace"][uid].items():
            votes = " / ".join({"A": "支持", "B": "反驳", "C": "无关或不明"}[v] for v in t["votes"])
            why = "、".join(t["reasons"]) or "保留为候选"
            role = next(
                (
                    title
                    for name, title in [("support", "支持"), ("oppose", "反驳")]
                    if k in r["rubric"][name]
                ),
                "干扰项",
            )
            parts.append(
                f"<section><b>{k}</b>{escape(r['evidence'][k])}<span>参考为{role}　·　模型 {votes}　·　{t['margin']:+.2f}　{escape(why)}</span></section>"
            )
        parts.append('<footer><a href="#top">返回索引 ↑</a></footer></article>')
    return "".join(parts) + "</body></html>"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    html = page(ev.read_json(args.run))
    with args.out.open("x", encoding="utf8") as f:
        f.write(html)
