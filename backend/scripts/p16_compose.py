"""Offline extractive drafting experiment. No rubric or labelled input."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from scripts import p16_writing_model as runner
from scripts.p15_predict import write


def prompt(row):
    facts = {k: v for k, v in row["evidence"].items() if k.startswith("E")}
    return [
        {"role": "system", "content": runner.SYSTEM},
        {
            "role": "user",
            "content": f"""拟写{row["title"]}，争点为“{row["focus"]}”。请识别属于其他项目、其他主体或其他作品的唯一无关材料，再分析本案。只输出两行。
第一行只写无关材料的编号，如E3。
第二行以“需核实”开头，写一句三十至八十字的分析。对照双方的具体材料与争议行为，保留原文关键词，说明差异是否影响争点。仅使用汉字、逗号、顿号，末尾一个句号。不要写主体名称、数字、编号、法条或断言。不要解释筛选过程。
{json.dumps(facts, ensure_ascii=False, sort_keys=True)}""",
        },
    ]


def neutral_prompt(row):
    messages = prompt(row)
    messages[1]["content"] = messages[1]["content"].replace(
        "第一行只写无关材料的编号，如E3。",
        "第一行只写应排除的材料编号，用大写字母E和一位阿拉伯数字表示。优先排除涉及另一个标的或其他当事人之间交易的材料。",
        1,
    )
    return messages


METHODS = {"compose-v1": prompt, "compose-v2": neutral_prompt}


def compose(row, selection):
    match = re.fullmatch(r"(E[1-5])\s*\n(需核实[\u4e00-\u9fff，、]{1,150}。)", selection)
    if not match:
        return ""
    ev = row["evidence"]
    chosen = [k for k in sorted(ev) if k.startswith("E") and k != match[1]]
    role = next(
        (
            term
            for title, term in [
                ("答辩", "请求驳回"),
                ("起诉", "请求"),
                ("代理", "代理人"),
                ("意见", "委托"),
            ]
            if title in row["title"]
        ),
        None,
    )
    lead = [k for k in chosen if role and role in ev[k]]
    missing = [
        m[1]
        for k in chosen
        if (m := re.search(r"(?:未附|未提交|缺少|未提供|未见)([\u4e00-\u9fff]{2,15})$", ev[k]))
    ]
    if len(lead) != 1 or len(missing) != 1 or len(chosen) != 4:
        return ""

    def cite(k):
        return f"{ev[k]}[{k}]。"

    a, b, c, d, e = row["sections"]
    return "\n".join(
        [
            row["title"],
            a,
            cite(lead[0]),
            b,
            *(cite(k) for k in chosen if k != lead[0]),
            c,
            match[2],
            d,
            cite("L1") if "L1" in ev else "未提供法律依据，待核。",
            e,
            "建议补充" + missing[0] + "。",
        ]
    )


def assemble(rows, record, method="compose-v1"):
    runner.validate(rows)
    if (
        record["prompts_sha256"] != digest([METHODS[method](r) for r in rows])
        or digest(record["drafts"]) != record["drafts_sha256"]
        or set(record["drafts"]) != {r["id"] for r in rows}
    ):
        raise ValueError("选择记录或提示摘要不匹配。")
    drafts = {
        r["id"]: compose(r, record["drafts"][r["id"]]) if r["id"] not in record["truncated"] else ""
        for r in rows
    }
    return {
        "method": method,
        "record": record,
        "drafts": drafts,
        "drafts_sha256": digest(drafts),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "model", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--batch", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--method", choices=METHODS, default="compose-v2")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("输出文件已存在。")
    rows = read_json(args.input)
    write(
        args.out,
        assemble(
            rows,
            runner.generate(rows, args.model, args.batch, build_prompt=METHODS[args.method]),
            args.method,
        ),
    )
