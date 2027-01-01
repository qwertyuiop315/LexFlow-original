"""Propose cross-document comparisons, never infer case-wide identities from aliases."""

import hashlib
import json
import re
from datetime import date
from itertools import combinations

from fastapi import HTTPException

from .p16_graph import compare_amounts

_ALIAS = re.compile(r"【(自然人|企业|机构|姓名|公司|合同编号)_\d+】")
_DATE = re.compile(r"(?<!\d)(\d{4})年(\d{1,2})月(\d{1,2})日")


def _compatible(left, right):
    if left == right:
        return True
    a, b = _ALIAS.fullmatch(left), _ALIAS.fullmatch(right)
    return bool(a and b and a[1] == b[1])


def _requester(node):
    return next((k for k in ("payer", "recipient") if node[k] == node["requester"]), None)


def _eligible(a, b):
    if a["span"]["document_id"] == b["span"]["document_id"] or a["blockers"] or b["blockers"]:
        return False
    if any(a[k] != b[k] for k in ("topic", "order")):
        return False
    if any(not _compatible(a[k], b[k]) for k in ("contract", "payer", "recipient")):
        return False
    # Even an apparent reversal of two redacted IDs should be resolved outside this view.
    if a["payer"] == b["recipient"] or a["recipient"] == b["payer"]:
        return False
    if any(row["requester"] and not _requester(row) for row in (a, b)):
        return False
    return not (a["requester"] and b["requester"] and _requester(a) != _requester(b))


def _day(node):
    # Only label an explicit, sole calendar day. No carry-over from adjacent sentences.
    text = node["span"]["quote"]
    days = _DATE.findall(text)
    if (
        len(days) != 1
        or re.search(
            r"截至|之前|以后|以前|之后|期间|左右|起至|当日|次日|翌日|[，,]|\d{4}[-/]", text
        )
        or text.count("年") != 1
        or text.count("月") != 1
        or text.count("日") != 1
    ):
        return None
    try:
        return date(*map(int, days[0]))
    except ValueError:
        return None


def _result(a, b, edge):
    lday, rday = _day(a), _day(b)
    timing = "至少一处缺少可比日期，需核实是否为同一时点。"
    if lday and rday:
        timing = "两处原文所列日期相同。"
        if lday != rday:
            early, late = (a, b) if lday < rday else (b, a)
            timing = f"按原文日期，{early['id']} 早于 {late['id']}，相隔 {abs((lday - rday).days)} 个日历日。"
    if edge["conflict"] and (lday is None or lday != rday):
        edge = {**edge, "label": edge["label"] + "，时点待核", "conflict": False}
    return {**edge, "timing": timing}


def cross_review(nodes, scope, review):
    if review and not review.confirmed:
        raise HTTPException(422, "请核对两份材料的合同、双方及给付方向。")
    choices = []
    confirmed = None
    truncated = False
    for a, b in combinations(nodes, 2):
        if not _eligible(a, b):
            continue
        edge = compare_amounts(a, b)
        if not edge:
            continue
        if len(choices) == 80:
            truncated = True
            break
        payload = json.dumps([scope, a, b], sort_keys=True, ensure_ascii=False).encode()
        pair = hashlib.sha256(payload).hexdigest()
        choices.append(
            {
                "pair": pair,
                "left": a["id"],
                "right": b["id"],
                "days": [d.isoformat() if d else None for d in (_day(a), _day(b))],
            }
        )
        if review and review.pair == pair:
            confirmed = {"pair": pair, **_result(a, b, edge)}
    if review and not confirmed:
        raise HTTPException(422, "所选关联已变化，请重新查找并核对原文。")
    return {"cross_candidates": choices, "cross_review": confirmed, "cross_truncated": truncated}
