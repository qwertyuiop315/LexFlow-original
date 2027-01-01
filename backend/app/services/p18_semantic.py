"""Local advisory checks. Only a whole, simple event can be called a paraphrase."""

import re
from decimal import Decimal

from .p16_graph import _PARTY

_PART = _PARTY.pattern
_EVENT = re.compile(
    rf"(?P<actor>{_PART})(?P<date>于\d{{4}}年\d{{1,2}}月\d{{1,2}}日)?"
    rf"(?P<state>已经|已|尚未|还未|未曾|未|应当|应|拟|计划|承诺|将)(?:向(?P<target>{_PART}))?"
    r"(?P<action>支付|付|收到|交付|签收|验收|授权|履行)"
    r"(?P<object>货款|款项|尾款|租金|定金|订金|违约金|货物|设备|软件|合同|作品|项目|工程)?"
    r"(?:(?P<amount>[0-9]{1,16}(?:\.[0-9]{1,4})?)(?P<unit>万元|元))?"
)
_PAYMENTS = {"货款", "款项", "租金", "尾款", "定金", "订金", "违约金"}
_CONDITION = re.compile(r"(?:如果|若|如|假如|只要|仅当)[^，,]+[，,](?:则|那么)?(.+)")
_STATE = {"已经": "已", "还未": "尚未"}
_NEGATIVE = {"未", "尚未", "未曾"}
_MODAL = {"应当", "应", "拟", "计划", "承诺", "将"}
_CLAIM = re.compile(rf"(?:{_PART})(?:主张|自称|声称|否认|辩称|称|认为|表示)[，,：:]?")
_INFERENCE = re.compile(
    r"因此|由此|据此|可见|足以证明|必然|显然|故应|构成违约|应当赔偿|履行完毕|验收合格|已证实"
)
_TITLES = {
    "review": "需人工复核",
    "unsupported": "引文不足以支持推断",
    "contradiction": "疑似矛盾",
    "paraphrase": "可能是转述",
}


def _hint(status, *reasons):
    return {"status": status, "title": _TITLES[status], "reasons": list(reasons)}


def _event(text):
    match = _EVENT.fullmatch(text)
    if not match:
        return None
    event = match.groupdict()
    event["state"] = _STATE.get(event["state"], event["state"])
    payment = event["amount"] or event["action"] in {"支付", "付"}
    if payment and event["object"] and event["object"] not in _PAYMENTS:
        return None
    if event["action"] == "付":
        if not event["amount"] and not event["object"]:
            return None
        event["action"] = "支付"
    unit = event.pop("unit")
    if unit:
        if event["action"] not in {"支付", "收到"}:
            return None
        event["amount"] = Decimal(event["amount"]) * (10000 if unit == "万元" else 1)
    return event


def assess(text, source):
    """Explain a mismatch against one known citation, never set the verification gate."""
    review = _hint("review", "无法对齐单一事实，请逐项核对主体、条件、时间和行为。")
    if any(c in text or c in source for c in "《》“”"):
        return review
    if set(_INFERENCE.findall(text)) - set(_INFERENCE.findall(source)):
        return _hint("unsupported", "草稿新增推断或结论性措辞，请另列推理过程和依据。")
    condition = _CONDITION.fullmatch(source)
    if condition and text == condition[1]:
        return _hint("unsupported", "草稿省略原句的前提，请补充条件成立的依据。")
    if _CLAIM.match(source) and not _CLAIM.match(text) and _event(text):
        return _hint("unsupported", "原句带有陈述或否认限定，请保留原发言人及其立场。")
    left, right = _event(source), _event(text)
    if not left or not right:
        return review
    changes = {key for key in left if left[key] != right[key]}
    if not changes:
        return _hint("paraphrase", "单句要素经有限同义词和金额单位换算后一致，仍需核对原文。")
    if changes == {"actor", "target"} and (left["actor"], left["target"]) == (
        right["target"],
        right["actor"],
    ):
        return _hint("contradiction", "行为发起方和相对方在草稿中对调，请核对方向。")
    if changes == {"state"}:
        a, b = left["state"], right["state"]
        if a in _MODAL and b in (_NEGATIVE | {"已"}):
            return _hint("unsupported", "义务、承诺或计划不能单独证明实际履行状态。")
        if "已" in {a, b} and {a, b} & _NEGATIVE:
            return _hint("contradiction", "同一行为的已发生与未发生表述相反，请核实时间范围。")
    if changes == {"amount"} and left["amount"] is not None and right["amount"] is not None:
        return _hint("contradiction", "金额换算为元后不同，请核实是否为同一笔款项。")
    if changes == {"date"} and left["date"] and right["date"]:
        return _hint("review", "行为日期写法或日期不同，请对照原件确认是否同一事件。")
    return review
