"""Offline independent evidence annotation. Reviewers receive only their HTML file."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from scripts import p17_bench as bench
from scripts.p15_predict import write

VERSION = "p17-evidence-review-v1"
OPTIONS = ("support", "oppose", "other")


def check_reviewers(reviewers):
    if (
        len(reviewers) != 2
        or not all(
            isinstance(r, str) and re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}", r)
            for r in reviewers
        )
        or reviewers[0].lower() == reviewers[1].lower()
    ):
        raise ValueError("请指定两个不同的审阅代号，每个限 1 至 32 位字母、数字、下划线或短横线。")


def sheet(reviewer):
    rows = []
    for item in sorted(bench.questions(), key=lambda r: digest([VERSION, reviewer, r["id"]])):
        mapping = {k: "" for k in item["evidence"] if k.startswith("E")}
        rows.append({**item, "labels": mapping, "issue": ""})
    return {
        "version": VERSION,
        "input_digest": bench.INPUT_DIGEST,
        "reviewer": reviewer,
        "rows": rows,
    }


def export(folder, reviewers):
    check_reviewers(reviewers)
    packets = [sheet(reviewer) for reviewer in reviewers]
    folder.mkdir(parents=True, exist_ok=False)
    for packet in packets:
        path = folder / f"review-{packet['reviewer']}.html"
        data = json.dumps(packet, ensure_ascii=False).replace("<", r"\u003c")
        with path.open("x", encoding="utf8") as stream:
            stream.write(PAGE.replace("__DATA__", data))


def completed(packet, reviewer):
    original = sheet(reviewer)
    if (
        not isinstance(packet, dict)
        or set(packet) != set(original)
        or any(packet[k] != original[k] for k in ("version", "input_digest", "reviewer"))
        or not isinstance(packet["rows"], list)
        or len(packet["rows"]) != len(original["rows"])
    ):
        raise ValueError("问卷审阅代号、版本或题数不匹配。")
    results = {}
    for a, b in zip(packet["rows"], original["rows"], strict=True):
        if (
            not isinstance(a, dict)
            or set(a) != set(b)
            or any(a[k] != b[k] for k in ("id", "focus", "evidence"))
        ):
            raise ValueError("题面或顺序已变化。")
        labels = a["labels"]
        if (
            not isinstance(labels, dict)
            or set(labels) != set(b["labels"])
            or any(v not in OPTIONS for v in labels.values())
            or not isinstance(a["issue"], str)
            or len(a["issue"]) > 300
        ):
            raise ValueError("逐条分类不完整或批注超过 300 字。")
        results[a["id"]] = (labels, bool(a["issue"].strip()))
    return results


def merge(reviewers, packets):
    check_reviewers(reviewers)
    if len(packets) != 2:
        raise ValueError("须有两份完整问卷。")
    left, right = [completed(p, r) for p, r in zip(packets, reviewers, strict=True)]
    pending = []
    disagreements = 0
    differences = 0
    total = 0
    for row in bench.cases():
        uid = row["id"]
        a, flag_a = left[uid]
        b, flag_b = right[uid]
        changed = sorted(k for k in a if a[k] != b[k])
        total += len(a)
        differences += len(changed)
        disagreements += bool(changed)
        reasons = []
        if changed:
            reasons.append("disagreement")
        if flag_a or flag_b:
            reasons.append("flagged")
        if not changed and any(
            sorted(k for k in a if a[k] == role) != row["rubric"][role]
            for role in ("support", "oppose")
        ):
            reasons.append("reference_mismatch")
        if reasons:
            pending.append({"id": uid, "reasons": reasons, "disputed_ids": changed})
    return {
        "version": VERSION,
        "synthetic": True,
        "reviewer_identity_verified": False,
        "input_digest": bench.INPUT_DIGEST,
        "gold_digest": bench.FROZEN_SHA256,
        "sheet_digests": [digest(p) for p in packets],
        "total": len(left),
        "disagreements": disagreements,
        "evidence_count": total,
        "agreement_count": total - differences,
        "pending": pending,
        "status": "hold" if pending else "consistent",
    }


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>LexFlow P17 证据方向盲审</title><style>
*{box-sizing:border-box}body{background:#f3f6f8;color:#192835;font:16px/1.65 system-ui;max-width:760px;margin:0 auto;padding:20px}h1{font-size:24px}h2{font-size:21px;line-height:1.45}header{color:#355169}section{background:white;border-radius:14px;padding:18px}fieldset{margin:12px 0;padding:10px;border:1px solid #c8d5dc;border-radius:8px}label,button{cursor:pointer}fieldset label{display:inline-block;padding:8px 10px 8px 0}input{accent-color:#116050}textarea{width:100%;font:inherit}button{font:inherit;padding:7px 14px;border:1px solid #b9cfd1;border-radius:9px;background:white;color:#0b5d59}button:disabled{opacity:.4;cursor:default}#save{background:#105b56;color:white}nav{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}small{display:block;overflow-wrap:anywhere}#status{font-weight:600;color:#156053}
</style><header><small id="who"></small><h1>逐条标记证据方向</h1>虚构题面。只按材料对主张的直接支持或反驳分类，不判断陈述真伪。核对主体、对象、版本、时间、行为和方向。其他交易、背景及间接线索归为其他。即使只有一方材料也须逐条标记。目录摘要不参与分类。请独立完成，关闭或刷新会丢失未导出的标注。</header>
<main><p id="status" aria-live="polite"></p><section><small id="ref"></small><h2 id="focus" tabindex="-1"></h2><div id="facts"></div><small id="law"></small><label>争议或歧义说明（可留空，勿填个人信息）<textarea id="issue" maxlength="300" rows="2"></textarea></label></section>
<nav><button id="prev">上一题</button><button id="next">下一题</button><button id="todo">查找未完成</button><button id="save">导出完整问卷</button></nav></main>
<script>
const form=__DATA__, $=id=>document.getElementById(id), complete=r=>Object.values(r.labels).every(Boolean);
let i=0;
$('who').textContent='LEXFLOW / P17 · 审阅代号 '+form.reviewer;
function refresh(){const done=form.rows.filter(complete).length;$('status').textContent=`第 ${i+1} 题　已完成 ${done} / ${form.rows.length}`;$('save').disabled=done<form.rows.length;$('todo').disabled=done===form.rows.length}
function show(index){i=index;const r=form.rows[i];$('ref').textContent='待查主张 · '+r.id;$('focus').textContent=r.focus;$('law').textContent=r.evidence.L1||'';$('facts').replaceChildren();$('issue').value=r.issue;
for(const k of Object.keys(r.labels)){const group=document.createElement('fieldset'),title=document.createElement('legend');title.textContent=k;group.append(title,document.createTextNode(r.evidence[k]),document.createElement('br'));
for(const [v,t] of [['support','支持'],['oppose','反驳'],['other','其他']]){const l=document.createElement('label'),b=document.createElement('input');b.type='radio';b.name=k;b.value=v;b.checked=r.labels[k]===v;b.onchange=()=>{r.labels[k]=v;refresh()};l.append(b,t);group.append(l)}$('facts').append(group)}
$('prev').disabled=i===0;$('next').disabled=i===form.rows.length-1;refresh();window.scrollTo(0,0)}
$('issue').oninput=()=>form.rows[i].issue=$('issue').value;
$('prev').onclick=()=>show(i-1);$('next').onclick=()=>show(i+1);
$('todo').onclick=()=>show(form.rows.findIndex(r=>!complete(r)));
$('save').onclick=()=>{if(!form.rows.every(complete))return;const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(form)],{type:'application/json'}));a.download=`review-${form.reviewer}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)};show(0);
</script></html>"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("export", "merge"))
    parser.add_argument("--reviewers", required=True, nargs=2)
    parser.add_argument("--files", type=Path, nargs=2)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "export" and not args.files:
            export(args.out, args.reviewers)
        elif args.command == "merge" and args.files:
            write(args.out, merge(args.reviewers, [read_json(p) for p in args.files]))
        else:
            parser.error("仅合并时应提供两份问卷。")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
