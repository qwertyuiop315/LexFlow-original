"""Read-only comparison of explicitly selected, citable, case-local events."""

import re
from datetime import date
from itertools import pairwise

from . import dossier_analysis as analysis

# Cross-document redaction numbers have no common namespace. Do not join them.
_SCOPE = re.compile(r"(?<![a-zA-Z0-9_-])(?:[A-Z][A-Z0-9_-]{0,15}|[甲乙丙丁])(?:项目|合同)")
_TOPICS = {
    "付款": re.compile("付款|支付|汇款|转账|付清|已付|未付|打款|到账|收款"),
    "交付": re.compile("交付|交货|移交|交接|交清"),
}
_PHASES = {
    "签约": re.compile("签订|签署|签约|订立"),
    "变更": re.compile("变更|顺延|延期|补充协议|调整|改为"),
    "履行": re.compile("实际履行|完成履行|验收|签收"),
    "违约记载": re.compile("违约(?!金)|逾期"),
    "诉讼": re.compile("起诉|立案|开庭|判决|上诉|诉讼"),
    "执行": re.compile("申请执行|强制执行|执行立案|执行完毕|执行终结|查封|扣划"),
}
_DOUBT = re.compile(
    r"争议|异议|否认|撤销|撤回|无效|作废|取消|未|不|没有|并非|反对|拒绝|无权|解除|终止|"
    r"条件|前提|假设|如果|若|拟|预计|计划|待|建议|主张|自称|声称|可能|申请延期|[？?]"
)
# Only a positive, single-purpose statement may enter a calculation. Match the
# entire normalized statement rather than accepting a substring after a denial.
_TERMS = {
    "原约定": re.compile(
        r"(?:原合同|主合同|合同)?(?:约定|规定)?(?:(?:应当?|须|最迟)于D前?T|T(?:日|时间|日期|期限|截止日)(?:为|是|至|定于)?D)"
    ),
    "变更后约定": re.compile(
        r"补充协议(?:约定|明确|规定)?(?:将)?T(?:日|时间|日期|期限|截止日)?(?:由D)?(?:顺延至|延期至|变更为|调整为|提前至|改为|改至)D"
    ),
    "履行记载": re.compile(
        r"(?:付款凭证|转账凭证|交付凭证|交货单|签收单|回单)?(?:显示|载明|记载|确认)?(?:(?:实际|已|已经)于D(?:完成|实际)?T(?:完毕|成功)?|于D(?:实际|已|已经)(?:完成)?T|实际T(?:日|日期|时间)(?:为|是)?D)"
    ),
}
_SENTENCE = re.compile(r"[^。！？!?；;\r\n]+[！？!?]?")
_MAX_EVENTS = 40


def _parse(text, topic):
    dates = list(analysis._days(text))
    valid = len(dates) == len(analysis._DAY.findall(text))
    day = dates[0] if valid and len(dates) == 1 else None
    topics = [name for name, pattern in _TOPICS.items() if pattern.search(text)]
    phases = [name for name, pattern in _PHASES.items() if pattern.search(text)]
    disputed = bool(_DOUBT.search(text))
    if topic not in topics:
        if not phases and not disputed:
            return None
        # Unscoped objections or amendments could qualify the selected terms.
        blocking = disputed or (not topics and "变更" in phases)
        return {
            "kind": "待核异议" if disputed else "、".join(phases),
            "day": day,
            "blocking": blocking,
        }
    unknown = {"kind": "待核异议" if disputed else "待核条款", "day": day, "blocking": True}
    actors = analysis._ROLE.findall(text)
    scopes = _SCOPE.findall(text)
    if (
        disputed
        or not valid
        or len(scopes) != 1
        or len(actors) != 1
        or actors[0].startswith("【")
        or len(topics) != 1
        or len(dates) not in (1, 2)
    ):
        return unknown
    # No literal internal symbols, partial installment markers or auxiliary verbs.
    normalized = analysis._ROLE.sub("", _SCOPE.sub("", text))
    if re.search("[DT]", normalized):
        return unknown
    normalized = analysis._DAY.sub("D", normalized)
    normalized = re.sub(r"付款(?!凭证)" if topic == "付款" else r"交付(?!凭证)", "T", normalized)
    normalized = re.sub(r"[，,：:\s]", "", normalized)
    for kind, pattern in _TERMS.items():
        if not pattern.fullmatch(normalized):
            continue
        if kind == "原约定" and not re.search("约定|规定|应|须|最迟|期限|截止日", normalized):
            return unknown
        if kind == "履行记载" and ("付款凭证" in text or "转账凭证" in text) and topic != "付款":
            return unknown
        if (
            kind == "履行记载"
            and ("交付凭证" in text or "交货单" in text or "签收单" in text)
            and topic != "交付"
        ):
            return unknown
        return {
            "kind": kind,
            "day": dates[-1],
            "previous": dates[0] if len(dates) == 2 else None,
            "actor": actors[0],
            "scope": scopes[0],
            "blocking": False,
        }
    return unknown


def _compare(nodes, topic, truncated):
    def stop(reason):
        return {"status": "withheld", "reason": reason, "answer": "材料不足", "support": []}

    if truncated:
        return stop("事件多于 40 条，未完整展示。请缩小核对范围。")
    if any(n["blocking"] for n in nodes):
        return stop("存在异议、未明确的变更或无法对齐的条款。请复核标记原句。")
    terms = [n for n in nodes if n["kind"] in _TERMS]
    groups = {kind: [n for n in terms if n["kind"] == kind] for kind in _TERMS}
    if any(len(group) > 1 for group in groups.values()):
        return stop("同一阶段有多条记载，可能涉及冲突或多次履行。")
    if not groups["原约定"] or not groups["履行记载"]:
        return stop(f"需要原约定和实际{topic}记录，各句须明确同一项目或合同代号、主体和完整日期。")
    if len({(n["actor"], n["scope"]) for n in terms}) != 1:
        return stop("主体或项目、合同代号不一致。")
    original = groups["原约定"][0]
    performed = groups["履行记载"][0]
    deadline = (groups["变更后约定"] or groups["原约定"])[0]
    if deadline["previous"] and deadline["previous"] != original["day"]:
        return stop("补充协议引用的原日期与原约定不一致。")
    if deadline is not original:
        clause = deadline["span"]["quote"]
        if (re.search("顺延至|延期至", clause) and deadline["day"] <= original["day"]) or (
            "提前至" in clause and deadline["day"] >= original["day"]
        ):
            return stop("变更方向和日期先后不一致。")
    support = [n["id"] for group in groups.values() for n in group]
    if len({n["span"]["document_id"] for n in terms}) < 2:
        return stop("请选取至少两份不同材料中的依据。")
    delta = (date.fromisoformat(performed["day"]) - date.fromisoformat(deadline["day"])).days
    label = f"晚 {delta} 天" if delta > 0 else f"早 {-delta} 天" if delta < 0 else "同日"
    chain = " → ".join(
        f"{n['kind']} {n['day']} [{n['span']['key']}]" for group in groups.values() for n in group
    )
    return {
        "status": "review_required",
        "answer": f"{original['scope']} · {original['actor']}的{topic}记载与{deadline['kind']}相比，{label}。",
        "reason": chain,
        "delta_days": delta,
        "support": support,
    }


def analyze(selected, topic):
    """selected maps E-labels to authorized passages. Spans are document-relative."""
    nodes = []
    for key, p in selected.items():
        for m in _SENTENCE.finditer(p["text"]):
            text = m.group().strip()
            node = _parse(text, topic)
            if not node:
                continue
            start = p["start"] + m.start() + len(m.group()) - len(m.group().lstrip())
            if (not m.start() and p.get("cut_left")) or (
                m.end() == len(p["text"]) and p.get("cut_right")
            ):
                node = {"kind": "片段边界待核", "day": None, "blocking": True}
            nodes.append(
                dict(
                    node,
                    span={
                        "key": key,
                        "document_id": p["document_id"],
                        "passage_id": p["id"],
                        "start": start,
                        "end": start + len(text),
                        "quote": text,
                    },
                )
            )
    truncated = len(nodes) > _MAX_EVENTS
    nodes = nodes[:_MAX_EVENTS]
    nodes.sort(key=lambda n: n["day"] or "~")
    for i, node in enumerate(nodes, 1):
        node["id"] = i
    edges = [
        {"from": a["id"], "to": b["id"], "relation": "同日" if a["day"] == b["day"] else "早于"}
        for a, b in pairwise(nodes)
        if b["day"]
    ]
    result = _compare(nodes, topic, truncated)
    support = result["support"]
    for a, b in pairwise(support):
        edges.append(
            {"from": a, "to": b, "relation": "对照履行" if b == support[-1] else "变更记载"}
        )
    return dict(result, topic=topic, nodes=nodes, edges=edges)
