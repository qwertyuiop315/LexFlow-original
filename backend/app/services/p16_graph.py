"""Build a read-only event graph from independently located, redacted quotations."""

import re
from itertools import combinations

from .p15_reason import calculate

# Deliberately narrow. Role tokens are mentions in one document, never case-wide IDs.
_PARTY = re.compile(
    r"【(?:自然人|企业|机构|姓名|公司)_\d+】|[甲乙丙丁戊己庚辛A-Z](?:方|公司|企业|单位|厂|银行|平台)"
    r"|被告人?|原告|被上诉人|上诉人|被申请人|申请人|买方|卖方|出租方|承租方|发包方|承包方|债权人|债务人"
)
_CONTRACT = re.compile(
    r"《[^《》。！？；\n]{1,40}(?:合同|协议)(?:书|[一二三四五六七八九十A-Z0-9])?》"
    r"|【合同编号_\d+】|(?:第[一二三四五六七八九十0-9]+份|[甲乙丙丁A-Z])合同|合同[甲乙丙丁A-Z](?!方|公司|企业|单位|厂|银行|平台|[A-Z0-9])"
)
_TOPIC = re.compile(
    "违约金|货款|工程款|服务费|租金|本金|利息|定金|保证金|经济损失|赔偿金|借款|价款|执行款|诉讼费|律师费|罚款|罚金|交付|交货|验收"
)
_STAGE = re.compile("一审|二审|再审|终审")
_ORDER = re.compile(r"第[一二三四五六七八九十\d]+(?:期|笔|批|次)")
_SEP = re.compile(r"，|(?<!\d),|,(?!\d)")
_EVENTS = (
    (
        "否认或未履行",
        r"否认|尚未|不曾|未曾|从未|未(?:向|付|交|收|支付|履行)|没有(?:向|付|交|收|支付|履行)",
    ),
    (
        "争议或限制",
        r"异议|争议|不(?:予|应|认可|支持)|撤销|驳回|无效|可能|预计|拟|假设|如果|作废|并非",
    ),
    ("诉讼请求", r"主张|诉请|请求|索赔|诉称|要求|声称|反诉"),
    ("裁判给付", r"判决|判令|判处|裁定|判赔|改判|获判"),
    ("约定", r"约定|应付|应当|应于|承诺|应向|应支付"),
    ("履行陈述", r"实付|实收|实际|已经|已向|已支付|已付|已收|已交|收讫|到账|付清|交清"),
    ("签署", r"签订|签署|签约"),
)


def _single(values):
    distinct = set(values)
    return next(iter(distinct)) if len(distinct) == 1 else ""


def _event(text):
    return next((label for label, pattern in _EVENTS if re.search(pattern, text)), "待核")


def _parties(text):
    # Keep a requester separate from the pair in “甲方请求判令乙方向甲方支付”.
    claim = re.search("诉请|请求|要求|主张|诉称|反诉", text)
    requester = _single(_PARTY.findall(text[: claim.start()])) if claim else ""
    actors = list(_PARTY.finditer(text[claim.end() :] if claim else text))
    context = text[claim.end() :] if claim else text
    parties = list(dict.fromkeys(_PARTY.findall(text)))
    if len(actors) == 2 and actors[0][0] != actors[1][0]:
        a, b = actors
        if re.fullmatch(
            "[应当已于经实际尚未曾仍须需否认0-9年月日 ]{0,30}(?:向|给)",
            context[a.end() : b.start()],
        ) and re.search("付|赔|给|交|汇|转|退|偿还|返还", context[b.end() :]):
            return parties, requester, a[0], b[0]
    return parties, requester, "", ""


def _node(f, idx):
    span = f["span"]
    quote = span["quote"]
    i, j = f["start"] - span["start"], f["end"] - span["start"]
    if not 0 <= i < j <= len(quote) or quote[i:j] != f["text"]:
        raise ValueError("原文与数值不符。")
    prefix = _SEP.split(quote[:i])[-1]
    suffix = _SEP.split(quote[j:])[0]
    clause = prefix + f["text"] + suffix
    contracts = _CONTRACT.findall(clause)
    core = _CONTRACT.sub("", clause)
    stage = _single(_STAGE.findall(core))
    event = _event(core)
    parties, requester, payer, recipient = _parties(core)
    topic = _single(_TOPIC.findall(core))
    order = _single(_ORDER.findall(core))
    contract = _single(contracts)
    blockers = []
    if f["cut"]:
        blockers.append("原句截断")
    if f["approximate"] or not f["units"]:
        blockers.append("范围或格式待核")
    if event in ("争议或限制", "待核", "签署") or re.search(_EVENTS[1][1], core):
        blockers.append("事件待核")
    if event == "履行陈述" and re.search(
        "声称|自称|据称|称|陈述|辩称|假如|是否|疑似|应当|须|需要", core
    ):
        blockers.append("履行待核")
    if event == "诉讼请求" and not requester:
        blockers.append("提出方待核")
    if not contract:
        blockers.append("合同待核")
    if not payer:
        blockers.append("给付方向待核")
    if not topic:
        blockers.append("事项待核")
    if event == "裁判给付" and not stage:
        blockers.append("审级待核")
    if (
        len(set(_STAGE.findall(core))) > 1
        or len(set(_ORDER.findall(core))) > 1
        or re.search("分别|合计|共同|连带|总额|其中|另行|另付|部分|抵扣|抵销|剩余|累计", core)
    ):
        blockers.append("归属待核")
    if f["kind"] == "amount" and re.search(
        "美元|欧元|港元|日元|澳元|加元|外币|美金|港币|日币|新台币", core
    ):
        blockers.append("币种待核")
    if f["kind"] == "amount" and core.count("元") > 1:
        blockers.append("同一分句含多笔金额")
    if f["kind"] == "date":
        blockers.append("日期仅定位")
    # A denial or request in an earlier clause can govern the apparent payment.
    if _SEP.search(quote) and re.search(
        "否认|主张|请求|称|驳回|未付|尚未|撤销|如果|假设|拟|可能", quote
    ):
        blockers.append("跨分句语境待核")
    return {
        **{k: f[k] for k in ("span", "start", "end", "text", "kind")},
        "id": f"F{idx}",
        "parties": parties,
        "requester": requester,
        "payer": payer,
        "recipient": recipient,
        "contract": contract,
        "stage": stage,
        "event": event,
        "topic": topic,
        "order": order,
        "blockers": blockers,
    }


def _relation(a, b):
    if a["blockers"] or b["blockers"] or a["span"]["document_id"] != b["span"]["document_id"]:
        return None
    if any(a[k] != b[k] for k in ("contract", "payer", "recipient", "topic", "order")):
        return None
    if a["requester"] and b["requester"] and a["requester"] != b["requester"]:
        return None
    return compare_amounts(a, b)


def compare_amounts(a, b):
    """Only call after validating scope and the two participants in each transfer."""
    try:
        same = calculate(a["text"], b["text"], "difference", "元") == "0元"
    except ValueError:
        return None
    events = {a["event"], b["event"]}
    conflict = False
    if events == {"否认或未履行", "履行陈述"}:
        if not same:
            return None
        label = "履行表述相反"
        conflict = True
    elif "否认或未履行" in events:
        return None
    elif len(events) > 1:
        label = "不同环节"
    elif a["stage"] != b["stage"]:
        if not a["stage"] or not b["stage"]:
            return None
        label = "审级对照"
    elif events == {"履行陈述"}:
        label = "多笔或重复记载"
    elif same:
        label = "金额相同"
    else:
        label = "同一口径金额不同"
        conflict = True
    return {
        "left": a["id"],
        "right": b["id"],
        "label": label,
        "same_amount": same,
        "conflict": conflict,
    }


def build(facts):
    """Never collapse nodes, even when normalized amounts agree. No client-provided facts."""
    if len(facts) > 40:
        raise ValueError("最多支持40处事实。")
    nodes = []
    seen = set()
    for f in sorted(facts, key=lambda x: (x["span"]["document_id"], x["start"], x["end"])):
        anchor = (f["span"]["document_id"], f["start"], f["end"])
        if anchor in seen:
            continue
        seen.add(anchor)
        nodes.append(_node(f, len(nodes) + 1))
    edges = [edge for a, b in combinations(nodes, 2) if (edge := _relation(a, b))]
    edges.sort(key=lambda e: not e["conflict"])
    return {"events": nodes, "edges": edges[:80], "links_truncated": len(edges) > 80}
