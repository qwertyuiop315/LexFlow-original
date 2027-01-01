"""Offline evidence-first QA. No answer keys are loaded by prediction or review triage."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import p15_facts, p15_reason
from app.services.p12_governance import digest, read_json


def validate(rows):
    seen = set()
    if not isinstance(rows, list) or not 1 <= len(rows) <= 3000:
        raise ValueError("请提供 1–3000 条无标签任务。")
    for r in rows:
        if not isinstance(r, dict) or set(r) != {"id", "question", "evidence", "documents"}:
            raise ValueError("只接受无标签题面。")
        uid, q, e, d = [r[k] for k in ("id", "question", "evidence", "documents")]
        if (
            not isinstance(uid, str)
            or not uid.strip()
            or uid in seen
            or not isinstance(q, str)
            or not 0 < len(q.strip()) <= 1024
            or not isinstance(e, dict)
            or not 1 <= len(e) <= 32
            or not isinstance(d, dict)
            or e.keys() != d.keys()
            or any(
                not re.fullmatch(r"E[1-9]\d?", k)
                or not isinstance(v, str)
                or not v.strip()
                or len(v) > 5000
                or not isinstance(d[k], str)
                or not d[k].strip()
                for k, v in e.items()
            )
        ):
            raise ValueError("任务编号、证据或出处格式无效。")
        seen.add(uid)
    return seen


def one(row):
    q, e, d = row["question"], row["evidence"], row["documents"]
    ranked = p15_facts.rank(q, e)
    plan = p15_reason.plan(q)
    spans = []
    operation = "extract"
    answer = "材料不足"
    if plan:
        operation = plan[0]
        result = p15_reason.infer(q, e, d, ranked)
        if result:
            answer = result["answer"]
            spans = result["spans"]
            operation = result["operation"]
    else:
        answer = p15_facts.answer(q, e)
        if answer != "材料不足":
            m = re.fullmatch(r"([^\[\]]+)\[(E[1-9]\d*)\]。?", answer)
            if not m or m[2] not in e:
                raise ValueError("摘录没有有效出处。")
            value, key = m.groups()
            matched = next(
                (r for r in ranked if r["supported"] and r["key"] == key and r["text"] == value),
                None,
            )
            if matched:
                spans = [{k: matched[k] for k in ("key", "start", "end", "text")}]
            elif e[key].count(value) == 1:
                start = e[key].index(value)
                spans = [{"key": key, "start": start, "end": start + len(value), "text": value}]
            else:
                answer = "材料不足"
    for t in spans:
        source = e[t["key"]]
        a, b = t["start"], t["end"]
        if not 0 <= a < b <= len(source) or source[a:b] != t["text"]:
            raise ValueError("复取数值失败。")
    if len({d[t["key"]] for t in spans}) > 1:
        raise ValueError("禁止跨文书组合自动答案。")
    return {
        "answer": answer,
        "spans": spans,
        "operation": operation,
        "status": "review_required" if spans else "withheld",
    }


def triage(rows, decisions, proposals):
    """Return opaque references only. Neither a preference label nor permission to train."""
    ids = validate(rows)
    if set(decisions) != ids or any(
        not isinstance(p, dict)
        or set(p) != ids
        or not all(isinstance(a, str) and a.strip() for a in p.values())
        for p in proposals
    ):
        raise ValueError("候选答卷必须完整且题号一致。")
    queue = []
    for row in rows:
        uid = row["id"]
        item = decisions[uid]
        variants = {a[uid].strip().rstrip("。") for a in proposals}
        variants.add(item["answer"].strip().rstrip("。"))
        reasons = []
        if len(variants) > 1:
            reasons.append("disagreement")
        if item["status"] == "withheld":
            reasons.append("withheld")
        if item["operation"] != "extract":
            reasons.append("calculation")
        if reasons:
            queue.append(
                {
                    "ref": digest(row),
                    "reasons": reasons,
                    "variants": len(variants),
                    "priority": 4 * ("disagreement" in reasons)
                    + 2 * ("withheld" in reasons)
                    + ("calculation" in reasons),
                }
            )
    return sorted(queue, key=lambda r: (-r["priority"], -r["variants"], r["ref"]))


def run(rows, proposals):
    validate(rows)
    decisions = {r["id"]: one(r) for r in rows}
    return {
        "input_digest": digest(rows),
        "proposal_digests": [digest(p) for p in proposals],
        "decisions": decisions,
        "review_only": triage(rows, decisions, proposals),
    }


def write(path, data):
    with path.open("x", encoding="utf8") as out:
        json.dump(data, out, indent=2, ensure_ascii=False, allow_nan=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--proposal", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write(args.out, run(read_json(args.input), [read_json(p) for p in args.proposal]))


if __name__ == "__main__":
    main()
