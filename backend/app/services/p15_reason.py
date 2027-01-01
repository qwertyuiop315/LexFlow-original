"""Exact two-value calculations. Automatic selection is for offline evaluation only."""

import re
from datetime import date, timedelta
from decimal import Decimal, localcontext

_MONEY = re.compile(r"([0-9]{1,3}(?:[,，][0-9]{3})+|[0-9]+)(\.[0-9]+)?(亿元|万元|元)")
_DATE = re.compile(r"([0-9]{4})年([0-9]{1,2})月(?:([0-9]{1,2})日)?")
_SCALE = {"元": 1, "万元": 10000, "亿元": 100000000}


def _read(text, unit):
    if not isinstance(text, str) or len(text) > 48:
        raise ValueError("数值格式无效。")
    if unit in _SCALE:
        m = _MONEY.fullmatch(text)
        if not m:
            raise ValueError("请选两个含单位的人民币金额。")
        n = m[1].replace(",", "").replace("，", "") + (m[2] or "")
        if len(n) > 24:
            raise ValueError("金额超出精度范围。")
        return Decimal(n) * _SCALE[m[3]] / _SCALE[unit]
    m = _DATE.fullmatch(text)
    if not m or (unit == "天" and not m[3]):
        raise ValueError("请选择完整日期，比较自然月时可使用年月。")
    try:
        d = date(int(m[1]), int(m[2]), int(m[3] or "1"))
    except ValueError:
        raise ValueError("原文日期无效。") from None
    return Decimal(d.toordinal() if unit == "天" else d.year * 12 + d.month)


def calculate(left: str, right: str, operation: str, unit: str) -> str:
    if operation not in ("sum", "subtract", "difference") or unit not in (*_SCALE, "天", "个月"):
        raise ValueError("不支持该操作或单位。")
    if unit not in _SCALE and operation != "difference":
        raise ValueError("日期仅支持绝对差。")
    with localcontext() as ctx:
        ctx.prec = 72
        a, b = _read(left, unit), _read(right, unit)
        result = a + b if operation == "sum" else a - b
        if operation == "difference":
            result = abs(result)
        return format(result.normalize(), "f") + unit


def plan(q):
    if re.search("相差|间隔|相隔|经过|历时|时隔", q):
        if re.search("(?:多少|几)[天日]", q):
            return "difference", "天"
        if re.search("(?:多少|几)个月", q):
            return "difference", "个月"
    if "连续" in q and "多少年" in q:
        return "duration", "年"
    money = re.search("(?:多少|几)(亿元|万元|元)", q)
    if money:
        if re.search("差额|相差|之差|差距", q):
            return "difference", money[1]
        if re.search("扣除|减去|多多少|少多少|增加了?多少|高出|低于", q):
            return "subtract", money[1]
        if re.search("(?:两|与|和|、).{0,40}(合计|总共|一共|之和|相加|共计)", q):
            return "sum", money[1]
    return None


def _grams(s):
    return {s[i : i + n] for n in (2, 3, 4) for i in range(len(s) - n + 1)}


def _clean(s):
    return re.sub(
        "有限公司|股份公司|公司|人民|多少|相差|个月|合计|几天|两项|的|与|和|通过|提出|[，。：、]",
        "",
        s,
    )


def _context(item, evidence):
    source = evidence[item["key"]]
    i, j = item["start"], item["end"]
    if not 0 <= i < j <= len(source) or source[i:j] != item["text"]:
        raise ValueError("候选偏移不匹配。")
    before = re.split("[。；！？]", source[max(0, i - 140) : i])[-1]
    after = re.split("[。；！？]|[0-9]{4}年[0-9]{1,2}月", source[j : j + 105])[0]
    return before, after


def _weight(item, part, other, q, evidence, unit):
    left, right = _context(item, evidence)
    if re.search(
        r"(?:不超过|超过|不低于|少于|约为|至少|至多|约|负|[-+近]|[0-9.])$", left
    ) or re.match("左右|以上|以下|余", right):
        return None
    when = unit in ("天", "个月")
    near = right if when else re.split("[，、]", left)[-1][-24:]
    clause = left[-18:] + right[:65] if when else re.split("[、]", left)[-1][-42:] + right[:5]
    actors = re.findall(r"[甲乙丙丁]方|[甲乙丙丁]公司", part)
    if actors and not any(actor in near or actor in clause for actor in actors):
        return None
    if (
        actors
        and not when
        and (local := re.findall(r"[甲乙丙丁]方|[甲乙丙丁]公司", near))
        and local[-1] not in actors
    ):
        return None
    if not when and re.search("分别处|分别罚", clause) and "分别" not in q:
        return None
    if re.search("(?:并未|尚未|否认|建议|拟于|假设|不予|预计|可能)", clause):
        return None
    if "不计" in q and re.search("合理|维权|共计|总计", near):
        return None
    if "一审" in q and "二审" in q and "经济损失" in q and "经济损失" not in near:
        return None
    if when and re.search("受理|批准|签订|撤销|宣判|立案|送达|登记|支付|申请执行", part):
        for verb in re.findall("受理|批准|签订|撤销|宣判|立案|送达|登记|支付|申请执行", part):
            if verb not in clause:
                return None
    a, b = _grams(_clean(part)), _grams(_clean(other))

    def sim(text):
        terms = _grams(_clean(text))
        return sum(len(t) - 1 for t in terms & a) - min(
            2, 0.36 * sum(len(t) - 1 for t in terms & (b - a))
        )

    value = sim(near) + 0.55 * sim(clause) + 0.12 * sim(left)
    if not when:
        if re.search("总额|合计", part):
            value += 10 if re.search("共计|共$|合计", near) else -5
        if "请求" in part:
            value += 10 if re.search("请求|主张|起诉", left) else -6
        if re.search("判赔|判决|一审|二审", part) and re.search("赔偿|判决|判令", left):
            value += 4
        if "一审" in part or "二审" in part:
            stage = item.get("stage", "")
            levels = re.findall(
                r"(?:民|刑|行|知)(初|终)(?:字第)?[0-9]+号|([一二])审",
                evidence[item["key"]][: item["start"]][-310:],
            )
            if levels:
                stage = "一审" if "".join(levels[-1]) in ("初", "一") else "二审"
            if re.search("民终|刑终|行终", left):
                stage = "二审"
            if re.search("民初|刑初|行初", left):
                stage = "一审"
            if stage in ("一审", "二审"):
                value += 12 if stage in part else -14
        if "罚款" in q and "罚款" not in left[-8:] + right[:6]:
            return None
    return value


def _result(pair, op, unit, value):
    tags = sorted({f["key"] for f in pair}, key=lambda k: int(k[1:]))
    return {
        "operation": op,
        "unit": unit,
        "spans": [{k: t[k] for k in ("key", "start", "end", "text")} for t in pair],
        "answer": value + "".join("[" + k + "]" for k in tags),
    }


def _years(ev, docs):
    intervals = []
    for k, s in ev.items():
        for m in re.finditer(
            r"(?:自|从)(\d{4}年\d{1,2}月\d{1,2}日)至(\d{4}年\d{1,2}月\d{1,2}日)", s
        ):
            if not re.search("授权|许可|期限", s[max(0, m.start() - 16) : m.start()]):
                continue
            try:
                start, end = [date.fromordinal(int(_read(v, "天"))) for v in m.groups()]
                exclusive = end + timedelta(days=1)
            except (ValueError, OverflowError):
                return None
            if start >= exclusive or (start.month, start.day) != (exclusive.month, exclusive.day):
                return None
            intervals.append(
                (start, exclusive, {"key": k, "start": m.start(), "end": m.end(), "text": m[0]})
            )
    if len(intervals) != 2:
        return None
    (a, b, x), (c, d, y) = sorted(intervals, key=lambda t: t[0])
    if b != c or docs[x["key"]] != docs[y["key"]]:
        return None
    return _result([x, y], "duration", "年", f"{d.year - a.year}年")


def infer(q, ev, docs, ranked):
    """Never receives a task category, expected answer, gold document or citation."""
    task = plan(q)
    if not task or not ev or docs.keys() != ev.keys() or not all(docs.values()):
        return None
    op, unit = task
    if op == "duration":
        return _years(ev, docs)
    if re.search("实际|已支付|已缴|工作日|复利|年利率", q):
        return None
    parts = re.split(
        "比|扣除|减去" if op == "subtract" else "到|与|和|至|、|及", q.split("，")[0], maxsplit=1
    )
    if len(parts) != 2:
        return None
    items = []
    for f in ranked:
        try:
            _read(f["text"], unit)
        except ValueError:
            continue
        if f.get("approximate"):
            continue
        items.append(f)
    if not items or len(items) > 80:
        return None
    if "维持" in q and "二审" in q and "一审" in q and op == "difference" and unit in _SCALE:
        matches = []
        for f in items:
            s = ev[f["key"]]
            i = f["start"]
            m = re.search("驳回上诉，维持原判", s[i:])
            if (
                m
                and "经济损失" in q
                and s[:i].endswith("经济损失")
                and re.search("民初|一审", s[:i])
                and not re.search("改判|撤销|部分维持", s)
            ):
                matches.append(
                    [f, {"key": f["key"], "start": i + m.start(), "end": i + m.end(), "text": m[0]}]
                )
        return _result(matches[0], "affirmed", unit, "0" + unit) if len(matches) == 1 else None
    scores = [[_weight(t, parts[i], parts[1 - i], q, ev, unit) for t in items] for i in (0, 1)]
    pairs = []
    for i, x in enumerate(items):
        for j, y in enumerate(items):
            if (
                i == j
                or docs[x["key"]] != docs[y["key"]]
                or (x["key"] == y["key"] and max(x["start"], y["start"]) < min(x["end"], y["end"]))
            ):
                continue
            a, b = scores[0][i], scores[1][j]
            if a is None or b is None or min(a, b) < 1:
                continue
            first, last = (y, x) if re.search("少多少|低于", q) else (x, y)
            val = calculate(first["text"], last["text"], op, unit)
            if val.startswith("-"):
                continue
            priority = int(x["key"][1:]) + int(y["key"][1:])
            score = a + b + 0.5 * min(a, b) - priority + 4 * (x["key"] == y["key"])
            pairs.append((score, first, last, val))
    if not pairs:
        return None
    pairs.sort(key=lambda p: -p[0])
    best, x, y, val = pairs[0]
    if best < 5 or any(s > best - 1 and other != val for s, _, _, other in pairs[1:]):
        return None
    return _result([x, y], op, unit, val)
