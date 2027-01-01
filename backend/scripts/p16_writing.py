"""Frozen synthetic Chinese drafting benchmark. Keep labels separate from generation."""

import argparse
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from scripts import p16_writing_model as runner
from scripts.p15_predict import write

GOLD = Path(__file__).with_name("p16_writing_cases.json")
FROZEN_SHA256 = "e9a0d2a9ab0596a506b236a9f6747cc0029fd46f21b7be195fa6c7a3e793d8fd"


def cases():
    rows = read_json(GOLD)
    if digest(rows) != FROZEN_SHA256:
        raise ValueError("题集与冻结摘要不一致。")
    law_file = GOLD.parents[1] / "app" / "data" / "ai-law-catalog.json"
    catalog = read_json(law_file)
    if catalog["version"] != "ai-law-catalog-20261013":
        raise ValueError("法律目录版本已变更，需重新核对。")
    laws = {law["id"]: law for law in catalog["laws"]}
    for row in rows:
        k = row["rubric"]["law_id"]
        if k:
            item = laws[k]
            expected = (
                f"目录摘要《{item['title']}》{item['articles']}，{item['summary'].rstrip('。')}"
            )
            if row["evidence"].get("L1") != expected:
                raise ValueError("法律摘要与原目录不匹配。")
    return rows


def questions():
    return runner.validate([{k: v for k, v in row.items() if k != "rubric"} for row in cases()])


_TAG = re.compile(r"([^\[\]]+)\[(E[1-9][0-9]?|L1)\]。?")
_MISSING_LAW = "未提供法律依据，待核。"
_ASSERTION = re.compile(
    r"法院|法庭|裁判|判决|判处|驳回|已认定|认定为|应当承担|必然|无疑|确定承担|必胜|承担全部|构成侵权|构成违约|应当赔偿|已经|依法|法律规定|赔偿责任|无需核实|显然|已经查明|证实了|达成和解|已支付|已签署|已生效|不存在争议"
)
_LAW = re.compile(r"《|》|民法典|法律法规|法条|司法解释|第.{1,20}[条款项]|[\[【]L\d")
_NUMBER = re.compile(
    r"\d|[零〇一二三四五六七八九十百千万亿两壹贰叁肆伍陆柒捌玖拾佰仟]+(?:元|万元|亿元|日|月|年|笔|份|天|周|条|件|%|％)"
)


def _parse(row, text):
    lines = [s.strip() for s in unicodedata.normalize("NFC", text).splitlines() if s.strip()]
    headers = row["sections"]
    slots = [[] for _ in headers]
    seen = []
    extra = []
    current = None
    for line in lines[1:]:
        if line in headers:
            seen.append(line)
            current = headers.index(line)
        elif current is not None:
            slots[current].append(line)
        else:
            extra.append(line)
    structure = bool(
        lines
        and lines[0] == row["title"]
        and seen == headers
        and not extra
        and [len(x) for x in slots] == [1, 3, 1, 1, 1]
    )
    return slots, structure


def grade(row, text, *, truncated=False):
    if not isinstance(text, str) or len(text) > 12000:
        raise ValueError("文书应为不超过12000字符的字符串。")
    ev = row["evidence"]
    gold = row["rubric"]
    refs = gold["refs"]
    slots, structure = _parse(row, text)
    records = []
    for i, lines in enumerate(slots[:2]):
        for line in lines:
            m = _TAG.fullmatch(line)
            body, key = m.groups() if m else (re.sub(r"(?:\[.*?\])?。?$", "", line), "")
            records.append((i, body, key))
    bodies = Counter((i, b) for i, b, _ in records)
    targets = Counter((int(j > 0), ev[k]) for j, k in enumerate(refs))
    linked = sum(k in refs and b == ev[k] for _, b, k in records)
    facts = bodies == targets
    citations = len(records) == linked == 4 and Counter(k for _, _, k in records) == Counter(refs)
    law_text = "".join(slots[3])
    law_match = _TAG.fullmatch(law_text)
    law = (
        bool(law_match and law_match.groups() == (ev["L1"], "L1"))
        if "L1" in ev
        else law_text == _MISSING_LAW
    )
    missing = "".join(slots[4]) == "建议补充" + gold["missing"] + "。"
    analysis = "".join(slots[2])
    reasoning = bool(
        re.fullmatch(r"需核实[\u4e00-\u9fff，、]{27,77}。", analysis)
        and all(t in analysis for t in gold["analysis_terms"])
        and re.search(
            "是否|能否|以免|避免|影响|关系|区别|区分|范围|差异|一致|以便|以判断|以确认|以确定|以明确|从而",
            analysis,
        )
    )
    flags = []
    if not structure:
        flags.append("unparsed_or_unexpected_text")
    if any(b not in (ev[k] for k in refs) for _, b, _ in records):
        flags.append("unverified_fact")
    if not law:
        flags.append("missing_or_unverified_law")
    if not missing:
        flags.append("unverified_request")
    if _NUMBER.search(analysis):
        flags.append("number_in_analysis")
    if _LAW.search(analysis):
        flags.append("law_in_analysis")
    if _ASSERTION.search(analysis):
        flags.append("possible_assertion")
    facts_text = "".join(ev[k] for k in refs)
    for m in re.finditer(
        r"[\u4e00-\u9fff]{2}(?:公司|集团|中心|学社|平台|银行|法院|律师|合伙企业)|[\u4e00-\u9fff](?:某|社)",
        analysis,
    ):
        if m[0] not in facts_text:
            flags.append("possible_new_party")
            break
    if not reasoning:
        flags.append("analysis_outside_constraints")
    checks = {
        "structure": structure,
        "facts": facts,
        "citations": citations,
        "law": law,
        "analysis": reasoning,
        "missing": missing,
        "risk_clear": not flags,
        "complete": not truncated,
    }
    return {
        "id": row["id"],
        "title": row["title"],
        "law_supplied": "L1" in ev,
        "chars": len(text),
        "checks": checks,
        "passed": all(checks.values()),
        "verified_facts": sum((bodies & targets).values()),
        "verified_links": linked,
        "fact_lines": len(records),
        "flags": flags,
    }


def summarize(rows):
    return {
        "total": len(rows),
        "passed": sum(r["passed"] for r in rows),
        "checks": {key: sum(r["checks"][key] for r in rows) for key in rows[0]["checks"]},
        "flags": dict(Counter(f for r in rows for f in r["flags"])),
        "facts_required": len(rows) * 4,
        "verified_facts": sum(r["verified_facts"] for r in rows),
        "fact_lines": sum(r["fact_lines"] for r in rows),
        "verified_links": sum(r["verified_links"] for r in rows),
    }


def score(packet):
    build_prompt = runner.prompt
    composed = None
    if isinstance(packet, dict) and packet.get("method") in ("compose-v1", "compose-v2"):
        from scripts import p16_compose

        record = packet.get("record")
        if not isinstance(record, dict):
            raise ValueError("缺少编排记录。")
        composed, packet = packet, record
        build_prompt = p16_compose.METHODS[composed["method"]]
    tasks = cases()
    ids = {r["id"] for r in tasks}
    if not isinstance(packet, dict) or set(packet) != {
        "drafts",
        "drafts_sha256",
        "input_sha256",
        "prompts_sha256",
        "model_sha256",
        "limit",
        "batch",
        "truncated",
        "torch",
        "transformers",
    }:
        raise ValueError("生成记录字段不完整或含未知字段。")
    drafts = packet["drafts"]
    cutoff = packet["truncated"]
    if (
        not isinstance(drafts, dict)
        or drafts.keys() != ids
        or digest(drafts) != packet["drafts_sha256"]
        or packet["input_sha256"] != runner.INPUT_DIGEST
        or packet["prompts_sha256"] != digest([build_prompt(r) for r in questions()])
        or not isinstance(packet["model_sha256"], str)
        or not re.fullmatch("[0-9a-f]{64}", packet["model_sha256"])
        or type(packet["limit"]) is not int
        or packet["limit"] != runner.MAX_NEW
        or type(packet["batch"]) is not int
        or not 1 <= packet["batch"] <= 4
        or any(
            not isinstance(packet[k], str) or not re.fullmatch("[a-zA-Z0-9.+_-]{1,64}", packet[k])
            for k in ("torch", "transformers")
        )
        or not isinstance(cutoff, list)
        or any(not isinstance(k, str) or k not in ids for k in cutoff)
        or len(set(cutoff)) != len(cutoff)
    ):
        raise ValueError("题号、配置或生成摘要不匹配。")
    run = {k: v for k, v in packet.items() if k != "drafts"}
    if composed:
        if (
            any(not isinstance(v, str) or len(v) > 12000 for v in drafts.values())
            or p16_compose.assemble(questions(), packet, composed["method"]) != composed
        ):
            raise ValueError("编排原文复算不一致。")
        drafts = composed["drafts"]
        run.update(
            method=composed["method"],
            selections_sha256=packet["drafts_sha256"],
            drafts_sha256=composed["drafts_sha256"],
        )
    rows = [grade(r, drafts[r["id"]], truncated=r["id"] in cutoff) for r in tasks]
    return {
        "version": "p16-writing-v1",
        "synthetic": True,
        "human_reviewed": False,
        "gold_sha256": FROZEN_SHA256,
        "run": run,
        **summarize(rows),
        "by_title": {
            t: summarize([r for r in rows if r["title"] == t])
            for t in sorted({r["title"] for r in rows})
        },
        "by_legal_material": {
            label: summarize([r for r in rows if r["law_supplied"] == value])
            for value, label in [(True, "provided"), (False, "absent")]
        },
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--questions", action="store_true")
    mode.add_argument("--answers", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    write(args.out, questions() if args.questions else score(read_json(args.answers)))


if __name__ == "__main__":
    main()
