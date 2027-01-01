"""Optional local-only second opinion for narrow, extractive evidence slots."""

import os
import re
from datetime import datetime
from pathlib import Path

from .p13_local import run_worker

# New, strictly typed slots. A model cannot override a conflicting document,
# change a source, infer an unstated subject, or turn an order into a receipt.
_SENTENCE = re.compile(r"[^。！？；\r\n]+")
_BLOCK = re.compile(
    r"未|无罪|否认|不予|建议|请求|主张|拟|撤销|改判|纠正|更正|再审|可能|假设|如果|并非|并未|尚需|缓刑|[?？]|<\|"
)
_PERSON = r"[\u4e00-\u9fa5]某[\u4e00-\u9fa5]"
_TERM = r"(?:[1-9]\d*年)?(?:[1-9]\d*个月)?(?:[1-9]\d*日)?"


def typed_span(q, ev, answer):
    parsed = re.fullmatch(r"([^\[\]\r\n]{2,50})\[(E[1-9]\d{0,3})\]。?", answer.strip())
    if not parsed or parsed[2] not in ev or _BLOCK.search(q.rstrip("？?")):
        return None
    value, key = parsed.groups()
    if (
        len(ev) > 128
        or any(re.search(r"[？?]|<\|", text) for text in ev.values())
        or sum(map(len, ev.values())) > 100000
    ):
        return None
    sentence = re.fullmatch(
        rf"({_PERSON})(?:被判处?|的)(罚金|拘役|有期徒刑)(?:的期限是多久|几个月|几年|多少元|多久|是多少元)[？?]?",
        q,
    )
    date = re.fullmatch(r"([\u4e00-\u9fa5]{2,20}法院)作出(二审)?判决的日期是(?:哪天|何时)[？?]?", q)
    offense = re.fullmatch(r"([\u4e00-\u9fa5]{2,20}(?:法院|中院))认定的罪名是什么[？?]?", q)
    if sentence:
        actor, slot = sentence.groups()
        if (
            (slot == "罚金") != ("元" in q)
            or ("几年" in q and "年" not in value)
            or ("几个月" in q and "个月" not in value)
        ):
            return None
        if not re.fullmatch(r"[1-9]\d*元" if slot == "罚金" else _TERM, value):
            return None
        pattern = rf"(?:[一二]审(?:以[\u4e00-\u9fa5]{{2,18}}罪)?|[\u4e00-\u9fa5]{{2,20}}法院(?:于\d{{4}}年\d{{1,2}}月\d{{1,2}}日)?)?判处?{actor}(?:拘役{_TERM}，并处)?{slot}({'[1-9][0-9]*元' if slot == '罚金' else _TERM})(?:、罚金\d+元|，并处罚金\d+元)?"
    elif date:
        actor, stage = date.groups()
        try:
            datetime.strptime(value, "%Y年%m月%d日")
        except ValueError:
            return None
        slot = "裁判日"
        day = r"(\d{4}年\d{1,2}月\d{1,2}日)"
        action = "驳回上诉，维持原判" if stage else "驳回[^，]{1,20}的诉讼请求"
        pattern = rf"(?:{day}，{actor}|{actor}于{day}){action}"
    elif offense:
        actor = offense[1]
        slot = "罪名"
        pattern = rf"{actor}(?:一审|二审)?认定(?:其|{_PERSON})犯([\u4e00-\u9fa5]{{2,24}}罪)"
    else:
        return None
    matches = []
    for k, text in ev.items():
        for m in _SENTENCE.finditer(text):
            s = m[0]
            if re.fullmatch(rf"{actor}提出上诉，[^，]{{2,40}}驳回上诉，维持原判", s):
                continue
            if _BLOCK.search(s.replace("诉讼请求", "诉请")) and not (
                offense
                and actor not in s
                and re.fullmatch(rf"{_PERSON}主张构成[\u4e00-\u9fa5]{{2,20}}罪", s)
            ):
                return None
            if actor in s and k != key:
                return None
            if actor not in s:
                if offense and re.search("认定|罪名|犯.+罪", s):
                    return None
                if (sentence and slot in s) or (date and "改判" in s):
                    return None
                continue
            found = re.fullmatch(pattern, s)
            if not found or value not in found.groups():
                return None
            matches.append({"key": k, "text": s, "start": m.start(), "end": m.end()})
    return matches[0] if len(matches) == 1 else None


def supplement(q, selected, answer, result):
    head = os.getenv("LEXFLOW_P14_HEAD")
    if (
        not head
        or result["status"] != "withheld"
        or any(p.get("cut_left") or p.get("cut_right") for p in selected.values())
    ):
        return result
    span = typed_span(q, {k: v["text"] for k, v in selected.items()}, answer)
    if not span:
        return result
    model = os.getenv("LEXFLOW_P13_MODEL", "")
    pin = os.getenv("LEXFLOW_P14_PIN", "")
    if not (
        Path(head).is_absolute()
        and Path(head).is_file()
        and Path(model).is_absolute()
        and Path(model).is_dir()
        and re.fullmatch("[0-9a-f]{64}", pin)
        and os.getenv("LEXFLOW_P13_DEVICE") == "cuda"
    ):
        raise ValueError("核验模型配置无效。")
    score = run_worker("p14_worker.py", [model, head, pin], [q, answer.split("[")[0], span["text"]])
    if (
        not isinstance(score, dict)
        or type(score.get("support")) not in (int, float)
        or not 0 <= score["support"] <= 1
    ):
        raise ValueError("模型结果异常。")
    if score.get("eligible") is not True or score.get("label") != "支持" or score["support"] < 0.7:
        return result
    return {
        "status": "review_required",
        "answer": answer.strip(),
        "relation": "原句与本地推断复核",
        "reason": f"本地模型支持分 {score['support']:.2f}，仅经合成样本校准。请核对原文、审级和后续裁判。",
        "spans": [span],
    }
