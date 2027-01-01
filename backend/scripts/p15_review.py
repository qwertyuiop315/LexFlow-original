"""Offline double review of the frozen, public P15 collection only."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p13_eval, p15_bench

VERSION = "p15-double-review-v1"


def _check_pair(reviewers):
    if (
        len(reviewers) != 2
        or any(
            not isinstance(r, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", r)
            for r in reviewers
        )
        or reviewers[0].lower() == reviewers[1].lower()
    ):
        raise ValueError("须指定两个不同的审阅编号，使用 1 至 32 位字母、数字、下划线或短横线。")


def _sheet(tasks, reviewer):
    ordered = sorted(tasks, key=lambda t: p13_eval._digest([VERSION, reviewer, t["id"]]))
    return {
        "version": VERSION,
        "reviewer": reviewer,
        "rows": [
            {**{k: t[k] for k in ("id", "doc", "question")}, "answer": "", "spans": [], "issue": ""}
            for t in ordered
        ],
    }


def export(folder, reviewers, out):
    _check_pair(reviewers)
    docs = p15_bench.corpus(folder)
    data = p15_bench.manifest()
    sources = {s["doc"]: {"url": s["source"], "text": docs[s["doc"]]} for s in data["sources"]}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=False)
    for reviewer in reviewers:
        payload = json.dumps(
            {"sheet": _sheet(data["tasks"], reviewer), "sources": sources}, ensure_ascii=False
        ).replace("<", r"\u003c")
        with (out / f"review-{reviewer}.html").open("x", encoding="utf8") as f:
            f.write(_PAGE.replace("__PAYLOAD__", payload))


def _validate(sheet, reviewer, tasks, docs):
    expected = _sheet(tasks, reviewer)
    if (
        not isinstance(sheet, dict)
        or sheet.keys() != expected.keys()
        or sheet["version"] != VERSION
        or sheet["reviewer"] != reviewer
        or not isinstance(sheet["rows"], list)
        or len(sheet["rows"]) != len(tasks)
    ):
        raise ValueError(f"{reviewer} 问卷版本、编号或题数错误。")
    answers = {}
    for row, blank in zip(sheet["rows"], expected["rows"], strict=True):
        ident = blank["id"]
        if (
            not isinstance(row, dict)
            or row.keys() != blank.keys()
            or any(row[k] != blank[k] for k in ("id", "doc", "question"))
        ):
            raise ValueError(f"{reviewer} 题集、顺序或题面有误，期望 {ident}。")
        answer, spans, issue = row["answer"], row["spans"], row["issue"]
        if (
            not isinstance(answer, str)
            or not answer.strip()
            or len(answer) > 100
            or answer != answer.strip()
            or not isinstance(issue, str)
            or len(issue) > 500
        ):
            raise ValueError(f"{reviewer} {ident} 短答案缺失或批注格式错误。")
        if not isinstance(spans, list) or (answer == "材料不足") != (len(spans) == 0):
            raise ValueError(f"{reviewer} {ident} 答案与证据不匹配。")
        text = docs[row["doc"]]
        end = 0
        for span in spans:
            if (
                not isinstance(span, list)
                or len(span) != 2
                or any(type(x) is not int for x in span)
                or not end <= span[0] < span[1] <= len(text)
            ):
                raise ValueError(f"{reviewer} {ident} 证据区间越界、重复或顺序错误。")
            end = span[1]
        answers[ident] = {"answer": answer, "spans": spans, "issue": issue.strip()}
    return answers


def merge(folder, reviewers, files):
    _check_pair(reviewers)
    if len(files) != 2:
        raise ValueError("须有两份独立问卷。")
    docs = p15_bench.corpus(folder)
    tasks = p15_bench.manifest()["tasks"]
    sheets = [
        json.loads(Path(file).read_text("utf-8-sig"), object_pairs_hook=p13_eval._unique)
        for file in files
    ]
    left, right = [
        _validate(sheet, r, tasks, docs) for r, sheet in zip(reviewers, sheets, strict=True)
    ]
    pending = []
    disagreements = 0
    for task in tasks:
        key = task["id"]
        a, b = left[key], right[key]
        reasons = [field for field in ("answer", "spans") if a[field] != b[field]]
        disagreements += bool(reasons)
        if a["issue"] or b["issue"]:
            reasons.append("flagged")
        if not reasons and (
            a["answer"] not in (task["aliases"] or ["材料不足"]) or a["spans"] != task["spans"]
        ):
            reasons.append("reference_mismatch")
        if reasons:
            pending.append(
                {
                    "id": key,
                    "doc": task["doc"],
                    "question": task["question"],
                    "reasons": reasons,
                    "reviews": {reviewers[0]: a, reviewers[1]: b},
                }
            )
    return {
        "version": VERSION,
        "reviewers": list(reviewers),
        "sheet_sha256": [p13_eval._digest(s) for s in sheets],
        "total": len(tasks),
        "disagreements": disagreements,
        "agreed": len(tasks) - disagreements,
        "pending_count": len(pending),
        "pending": pending,
        "identity_verified": False,
        "adjudicated": False,
    }


_PAGE = """<!doctype html><html lang="zh"><meta charset="utf-8"><title>P15 独立审阅</title>
<style>body{max-width:950px;margin:2em auto;padding:0 1em;font:17px/1.8 system-ui;color:#172d42}button,input{padding:.5em;margin:4px;font:inherit}button{cursor:pointer}article{border:1px solid #9eb3c8;padding:1em;height:36vh;overflow:auto}#question{font-size:1.3em}#answer,#issue{width:70%}small{color:#385875}a{color:#075985}</style>
<h2 id="title"></h2><button id="prev">上一题</button><button id="next">下一题</button><button id="todo">下一道未填题</button><button id="save">下载进度或交卷</button>
<div><small>本页不自动保存，请定期下载。继续审阅时选择本人保存的 JSON 文件。</small><input id="resume" type="file" accept=".json"></div>
<strong id="question"></strong> <a id="source" target="_blank" rel="noreferrer">官网原文</a>
<article id="text"></article><small>在上方正文中选中最短证据，再点添加。计算题请分别选择每个操作数。区间从零开始，右端不含。</small>
<div><button id="add">添加所选证据</button><button id="clear">清空证据</button><button id="deny">材料不足并清空证据</button></div><div id="quotes"></div>
<label>短答案<input id="answer" maxlength="100"></label><br><label>争议点<input id="issue" maxlength="500" placeholder="可选，填写后提交裁决"></label>
<script id="data" type="application/json">__PAYLOAD__</script>
<script>
const $=id=>document.getElementById(id), {sheet,sources}=JSON.parse($('data').textContent);
let i=0;const current=()=>sheet.rows[i];
function display(){
 const r=current(),s=sources[r.doc];
 $('title').textContent=`P15 · ${sheet.reviewer} · ${i+1} / ${sheet.rows.length}`;
 $('question').textContent=r.question; $('source').href=s.url;
 $('text').textContent=s.text; $('text').scrollTop=0;
 $('answer').value=r.answer;$('issue').value=r.issue;quotes();
}
function quotes(){const r=current(),t=Array.from(sources[r.doc].text);$('quotes').textContent=r.spans.map(([a,b])=>`[${a},${b}) ${t.slice(a,b).join('')}`).join(' · ')}
$('prev').onclick=()=>{if(i>0){i--;display()}};
$('next').onclick=()=>{if(i+1<sheet.rows.length){i++;display()}};
$('todo').onclick=()=>{for(let k=1;k<=sheet.rows.length;k++){const j=(i+k)%sheet.rows.length,r=sheet.rows[j];if(!r.answer||((r.answer==='材料不足')!==(!r.spans.length))){i=j;display();return}}alert('已填写全部题目，请下载问卷。')};
for(const field of ['answer','issue'])$(field).oninput=()=>current()[field]=$(field).value.trim();
$('clear').onclick=()=>{current().spans=[];quotes()};
$('deny').onclick=()=>{$('clear').click();$('answer').value=current().answer='材料不足'};
$('add').onmousedown=e=>e.preventDefault();
$('add').onclick=()=>{
 const sel=getSelection(),range=sel.rangeCount&&sel.getRangeAt(0),node=$('text').firstChild;
 if(!range||range.collapsed||range.startContainer!==node||range.endContainer!==node)return alert('请在正文中选取文字');
 const [a,b]=[range.startOffset,range.endOffset].map(x=>Array.from(node.data.slice(0,x)).length),r=current();
 if(r.spans.some(([x,y])=>x<b&&a<y))return alert('区间重叠');
 r.spans.push([a,b]);r.spans.sort((x,y)=>x[0]-y[0]);quotes();
};
$('save').onclick=()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(sheet)],{type:'application/json'}));a.download=`review-${sheet.reviewer}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)};
const sourceLengths=Object.fromEntries(Object.entries(sources).map(([k,v])=>[k,Array.from(v.text).length]));
function validDraftRow(r,j){
 if(!r||Object.keys(r).length!==6||['id','question','doc'].some(k=>r[k]!==sheet.rows[j][k]))return false;
 if(typeof r.answer!=='string'||r.answer.trim()!==r.answer||Array.from(r.answer).length>100||
    typeof r.issue!=='string'||Array.from(r.issue).length>500||!Array.isArray(r.spans))return false;
 let end=0;
 for(const p of r.spans){
  if(!Array.isArray(p)||p.length!==2||!p.every(Number.isSafeInteger)||
     p[0]<end||p[0]>=p[1]||p[1]>sourceLengths[r.doc])return false;
  end=p[1];
 }
 return true;
}
$('resume').onchange=async e=>{
 const input=e.target,file=input.files[0];input.value='';if(!file)return;
 try{
  const x=JSON.parse(await file.text());
  if(Object.keys(x).length!==3||x.reviewer!==sheet.reviewer||x.version!==sheet.version||
     !Array.isArray(x.rows)||x.rows.length!==sheet.rows.length||!x.rows.every(validDraftRow))throw Error();
  if(confirm('用文件中的进度替换当前页面的填写内容？')){sheet.rows=x.rows;display()}
 }catch{alert('文件与当前问卷不匹配，或填写内容超出范围。')}
};
display();
</script></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--reviewers", nargs=2, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--merge", nargs=2, type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.export:
        export(args.corpus, args.reviewers, args.out)
    else:
        report = merge(args.corpus, args.reviewers, args.merge)
        with args.out.open("x", encoding="utf8") as f:
            json.dump(report, f, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
