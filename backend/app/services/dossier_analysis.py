"""Deterministic, local analysis of a single revalidated dossier snapshot.

No shared corpus or text cache. Positions are half-open Unicode code point offsets
within the confirmed document. A discrepancy is a review lead, never a finding.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter, defaultdict, deque
from datetime import date
from decimal import Decimal

# Bound the review projection independently of the search corpus.
_MAX_EVENTS = 400
_MAX_PAIRS = 120
_MAX_NAMES = 160
_MAX_MENTIONS = 120
_SENTENCE = re.compile(r"[^。！？!?；;\r\n]{1,259}[。！？!?；;]?")
_DAY = re.compile(r"(?<!\d)(\d{4})[年./-](\d{1,2})[月./-](\d{1,2})(?!\d)日?")
_DAY_COMMA = re.compile(_DAY.pattern + r",(?=\d)")
_CASH = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3}){1,5}|\d{1,16})(\.\d{1,4})?\s*(亿|万|千)?元")
_ROLE = re.compile(
    r"【(?:自然人|企业|机构|组织|姓名|公司)_\d{1,8}】|[甲乙丙丁]方|原告|被告|"
    r"申请人|被申请人|承包人|发包人|买方|卖方|用人单位|劳动者|开发方|委托方"
)
_PROJECT = re.compile(
    r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}项目|[甲乙丙丁]项目|"
    r"项目[A-Za-z0-9][A-Za-z0-9_-]{0,31}|《[^》\n]{1,40}》项目"
)
_INSTALLMENT = re.compile(
    r"首付款?|首款|尾款|定金|预付款|质保金|第[一二三四五六七八九十\d]+[期笔批]"
)
# An installment may omit the verb, e.g. 第二笔三万元以验收为条件.
# Treat it as a payment lead only for the exact amount and a nearby condition.
_INSTALLMENT_SUM = re.compile(
    r"第[一二三四五六七八九十百\d]{1,5}[笔期]款?\s*"
    + _CASH.pattern
    + r"(?=\s*以[^。；;！？\n]{1,32}为(?:条件|前提))"
)
_VERSION = re.compile(r"(?i)(?<![a-z\d])v\d{1,5}(?:\.\d{1,5}){0,3}(?![a-z\d])")
_TOPICS = {
    "交付": (
        "交付",
        "交货",
        "交接",
        "移交",
        "交付期",
        "交付日",
        "交付时间",
        "交付日期",
        "交付期限",
    ),
    "付款": (
        "付款",
        "支付",
        "汇款",
        "转账",
        "打款",
        "给付",
        "结款",
        "收款",
        "到账",
        "已付",
        "未付",
    ),
    "价款": ("价款", "合同总价", "总价款", "合同金额", "报价", "合同价款"),
    "验收": ("验收", "签收", "验收通过"),
    "授权": ("授权", "许可", "使用权"),
    "签约": ("签署", "签订", "签约", "订立"),
    "解除": ("终止", "解除", "解约"),
    "上线": ("上线", "发布", "投产"),
    "通知": ("通知", "函告", "送达"),
    "入职": ("入职", "入司"),
    "离职": ("离职", "辞职", "辞退"),
    "工资": ("工资", "薪资", "薪酬"),
    "权属": ("权属", "归属", "著作权人"),
}
_CHANGE = re.compile(r"顺延|延期|推迟|延后|变更|改为|调整[为至]|提前至|改至")
_DENIAL = re.compile(
    r"不同意|未同意|不认可|不承认|否认|拒绝|反对|未曾|从未|没有|尚未|未予|"
    r"未(?:按期|如期|能|完成|予以|经|予)?(?:交付|交货|付款|支付|验收|签收|授权|许可|签署|签订|到账|收到|付清)"
    r"|不(?:予|再)?(?:交付|付款|支付|验收|签收|授权|许可)|无权|未付"
)
_CONDITIONAL = re.compile(r"如果|假如|若|以.{1,24}为(?:条件|前提)|待确认|拟于|是否|[？?]")
_DEADLINE = re.compile(r"约定|应当|应于|须于|最迟|截至|期限|截止|日期|交付日|计划|日前|之前")
_ACTUAL = re.compile(r"实际|已(?:经|于|付|交|完成|验收|签)|完成了|到账")
_AMENDMENT = re.compile("补充协议|" + _CHANGE.pattern)


def _days(text):
    for match in _DAY.finditer(text):
        try:
            yield date(*map(int, match.groups())).isoformat()
        except ValueError:
            continue


def _amounts(text):
    for match in _CASH.finditer(_normalize(text)):
        base, fraction, unit = match.groups()
        amount = Decimal(base.replace(",", "") + (fraction or ""))
        shift = {None: 0, "千": 3, "万": 4, "亿": 8}[unit]
        yield format(amount.scaleb(shift).normalize(), "f") + "元"


def _topic(text):
    # Specific deadlines override an earlier "签订" or "通知" in a preamble.
    for action in ("交付", "验收", "付款", "上线"):
        if any(action + suffix in text for suffix in ("日", "时间", "期限", "截止")):
            return action
    choices = [
        (text.find(word), key) for key, words in _TOPICS.items() for word in words if word in text
    ]
    if choices:
        return min(choices)[1]
    return ""


def _subjects(text):
    return list(dict.fromkeys(_ROLE.findall(text)))


def _events(part):
    for match in _SENTENCE.finditer(part["text"]):
        quote = match.group().strip()
        if not quote:
            continue
        days = list(_days(quote))
        amounts = list(_amounts(quote))
        topic = _topic(quote)
        denied = bool(_DENIAL.search(quote))
        changed = bool(_CHANGE.search(quote))
        if not (days or amounts or topic):
            continue
        start = part["start"] + match.start() + len(match.group()) - len(match.group().lstrip())
        # For an explicit "原定...改为..." use the replacement date. Keep the
        # complete sentence so both dates remain inspectable.
        stance = (
            "条件或疑问"
            if _CONDITIONAL.search(quote)
            else "否定或异议"
            if denied
            else "变更"
            if changed
            else "陈述"
        )
        yield {
            "passage_id": part["id"],
            "start": start,
            "end": start + len(quote),
            "quote": quote,
            "date": days[-1 if changed else 0] if days else "",
            "subject": "、".join(_subjects(quote)[:6]),
            "topic": topic or ("金额" if amounts else "日期"),
            "amount": amounts[-1 if changed else 0] if amounts else "",
            "stance": stance,
        }


def _comparison(event, document_id):
    quote = event["quote"]
    names = set(_subjects(quote))
    # Redaction labels can be allocated independently per document.
    names = {(document_id, n) if n.startswith("【") else n for n in names}
    return {
        "doc": document_id,
        "actors": names,
        "projects": set(_PROJECT.findall(quote)),
        "parts": set(_INSTALLMENT.findall(quote)),
        "versions": set(_VERSION.findall(quote.lower())),
        "actual": bool(_ACTUAL.search(quote)),
        "deadline": bool(_DEADLINE.search(quote) or _AMENDMENT.search(quote)),
        "denied": event["stance"] == "否定或异议",
        "multiple": len(set(_amounts(quote))) > 1 or len(set(_days(quote))) > 1,
    }


def _difference(a, b, x, y):
    if x["doc"] == y["doc"] or x["parts"] != y["parts"]:
        return ""
    if "条件或疑问" in (a["stance"], b["stance"]):
        return ""
    for field in ("actors", "projects", "versions"):
        if x[field] and y[field] and x[field].isdisjoint(y[field]):
            return ""
    if x["denied"] != y["denied"]:
        return f"{a['topic']}存在否定或异议，请核对陈述对象和时间"
    if x["denied"] or x["multiple"] or y["multiple"]:
        return ""
    if x["actual"] != y["actual"] and (x["deadline"] or y["deadline"]):
        return ""
    # Two distinct transactions are not necessarily inconsistent.
    distinct_dates = a["date"] and b["date"] and a["date"] != b["date"]
    if distinct_dates and (
        (x["deadline"] and y["deadline"])
        or (
            a["topic"] in ("签约", "交付", "验收", "解除", "入职", "离职")
            and not (x["actual"] and y["actual"])
        )
    ):
        return f"{a['topic']}日期不同，请核对是否有补充约定或不同批次"
    if not distinct_dates and a["amount"] and b["amount"] and a["amount"] != b["amount"]:
        return f"{a['topic']}金额不同，请核对计价口径和对应款项"
    return ""


def _conflicts(events, docs):
    groups = defaultdict(list)
    for right, event in enumerate(events):
        topic = event["topic"]
        if topic in ("日期", "金额"):
            continue
        y = _comparison(event, docs[event["passage_id"]])
        for left, x in groups[topic]:
            reason = _difference(events[left], event, x, y)
            if reason:
                yield {"left": left, "right": right, "reason": reason}
        groups[topic].append((right, y))


def analyze(passages: list[dict]) -> dict:
    """Produce a bounded timeline, possible discrepancies and mention index."""
    docs = {}
    mentions = {}
    head = []
    tail = deque(maxlen=_MAX_EVENTS // 2)
    limited = False
    for part in passages:
        pid = part["id"]
        docs[pid] = part["document_id"]
        for name in dict.fromkeys(_ROLE.findall(part["text"]) + _PROJECT.findall(part["text"])):
            if name.startswith("【"):
                name = f"材料 #{docs[pid]} · {name}"
            if name not in mentions and len(mentions) >= _MAX_NAMES:
                limited = True
                continue
            ids = mentions.setdefault(name, [])
            if len(ids) == _MAX_MENTIONS:
                limited = True
            else:
                ids.append(pid)
        for event in _events(part):
            if len(head) < _MAX_EVENTS // 2:
                head.append(event)
            else:
                if len(tail) == tail.maxlen:
                    limited = True
                tail.append(event)
    events = sorted([*head, *tail], key=lambda e: e["date"] or "9999-99-99")
    pairs = []
    for pair in _conflicts(events, docs):
        if len(pairs) == _MAX_PAIRS:
            limited = True
            break
        pairs.append(pair)
    return {
        "events": events,
        "conflicts": pairs,
        "entities": [{"name": n, "passage_ids": ids} for n, ids in mentions.items()],
        "limited": limited,
    }


# Lexical retrieval and concept retrieval are independent ranking signals.
# Keep sparse counts for query terms only. Input text is never globally cached.
_TOKENS = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]+")
_FILLER = re.compile(
    r"请问|请查找|请查询|请说明|请帮我|查一下|有关|关于|本案|材料中|是怎样的|是什么|"
    r"什么时候|哪一天|何时|几号|多少|有哪些|什么|是否|怎么|如何|的|了|吗|呢"
)
_CONCEPTS = {
    **_TOPICS,
    "延期": ("延期", "延后", "推迟", "顺延", "延迟"),
    "异议": ("异议", "不同意", "反对", "否认", "不认可", "拒绝"),
    "源码": ("源代码", "源码", "原始代码"),
    "补充协议": ("补充协议", "补充合同", "补充约定"),
    "违约金": ("违约金", "违约赔偿金"),
    "赔偿": ("赔偿", "赔付", "赔偿金"),
    "利息": ("利息", "利率", "计息"),
    "发票": ("发票", "开票"),
    "账号": ("账号", "银行账户", "银行卡号"),
    "身份证": ("身份证", "证件号码"),
    "定金": ("定金",),
}


def _normalize(text):
    folded = unicodedata.normalize("NFKC", text).lower()
    if "," in folded:
        # In “2025-01-03，100元” the day is not a thousands group. Preserve
        # offsets and keep commas inside grouped amounts (including malformed
        # groups, whose numeric suffix must not become a standalone amount).
        folded = _DAY_COMMA.sub(lambda m: m[0][:-1] + " ", folded)
        folded = re.sub(r"(?<!\d),(?=\d)", " ", folded)
    return folded


def _tokens(text):
    for word in _TOKENS.findall(text):
        if word.isascii():
            yield word
        else:
            for index in range(len(word) - 1):
                yield word[index : index + 2]


def _concepts(text):
    return {k for k, words in _CONCEPTS.items() if any(w in text for w in words)}


def _measures(text):
    return {*_days(text), *_amounts(text)}


def _measure_spans(raw, numbers):
    # NFKC allows full-width digits. Map any expanded ligatures back to the
    # source code points before centering an excerpt or displaying a term.
    folded = _normalize(raw)
    offsets = None
    if len(folded) != len(raw):
        offsets = [i for i, char in enumerate(raw) for _ in _normalize(char)]
    for pattern in (_DAY, _CASH):
        for m in pattern.finditer(folded):
            if numbers.intersection(_measures(m.group())):
                if offsets is None:
                    yield m.span()
                elif len(offsets) == len(folded):
                    yield offsets[m.start()], offsets[m.end() - 1] + 1


def evidence_anchor(text, terms, query):
    """Prefer a requested value to a longer, repeated heading in the same passage."""
    numbers = _measures(_normalize(query))
    if numbers:
        for start, _ in _measure_spans(text, numbers):
            return start
    for term in terms:
        if term and (match := re.search(re.escape(term), text, flags=re.IGNORECASE)):
            return match.start()
    return 0


def _source_terms(raw, counts, matched, numbers, words):
    # The reader centers its excerpt on a literal hit. For a synonym or a
    # converted amount, point it at the evidence wording, not the query term.
    hits = {alias for k in matched for alias in _CONCEPTS[k] if alias in raw}
    lowered = raw.lower()
    hits.update(w for w in words if 2 <= len(w) <= 64 and w in lowered)
    hits.update(t for t in counts if t in lowered)
    measures = {raw[a:b] for a, b in _measure_spans(raw, numbers)} if numbers else set()
    hits.update(measures)
    if not hits:
        # Full-width identifiers are common in scanned contracts.
        hits.update(
            t for t in re.findall(r"[Ａ-Ｚａ-ｚ０-９A-Za-z0-9._-]+", raw) if _normalize(t) in counts
        )
    return sorted(hits, key=lambda t: (t not in measures, -len(t), t))[:12]


def search(passages: list[dict], query: str, limit: int = 8) -> list[dict]:
    """Fuse BM25 and exact/semantic matches with reciprocal ranks; abstain on weak hits."""
    query = _normalize(query).strip()
    if not query or not passages or limit <= 0:
        return []
    cleaned = _FILLER.sub(" ", query)
    terms = set(_tokens(cleaned))
    concepts = _concepts(cleaned)
    numbers = _measures(cleaned)
    words = _TOKENS.findall(cleaned)
    # Require explicit identifiers and standalone numbers, but compare amounts
    # and calendar dates by value across alternative textual representations.
    without_units = _CASH.sub(" ", _DAY.sub(" ", cleaned))
    identifiers = {w for w in _TOKENS.findall(without_units) if w.isascii()}
    required = concepts & {"违约金", "赔偿", "利息", "发票", "账号", "身份证", "定金"}
    roles = set(_ROLE.findall(cleaned))
    if not terms:
        return []
    # Exclude role labels from the topical evidence requirement.
    content = set(_tokens(_ROLE.sub(" ", cleaned)))
    rows = []
    df = Counter()
    total = 0
    for part in passages:
        text = _normalize(part["text"])
        counts = Counter(token for token in _tokens(text) if token in terms)
        # Overlap windows exist only to retrieve terms split across a hard
        # boundary. They must not alter document frequencies for ordinary hits.
        if "seam" not in part:
            df.update(counts.keys())
            total += len(text)
        if identifiers - counts.keys() or (numbers and not numbers <= _measures(text)):
            continue
        if roles and roles.isdisjoint(_ROLE.findall(text)):
            continue
        matched = _concepts(text) & concepts
        if (
            concepts == {"付款"}
            and numbers
            and not matched
            and any(numbers <= _measures(m.group()) for m in _INSTALLMENT_SUM.finditer(text))
        ):
            matched.add("付款")
        lexical = content & counts.keys()
        if (concepts and not matched) or not required <= matched:
            continue
        if content and not (matched or numbers or len(lexical) >= math.ceil(len(content) * 0.3)):
            continue
        if not (counts or matched or numbers):
            continue
        exact = sum(len(w) for w in words if w in text) / max(1, sum(map(len, words)))
        thematic = len(matched) / max(1, len(concepts))
        relevance = 2 * exact + thematic + len(lexical) / max(1, len(content)) + bool(numbers)
        signals = _source_terms(part["text"], counts, matched, numbers, words)
        if "seam" in part:
            seam = part["seam"]
            raw = part["text"].lower()
            if not any(
                raw.find(t.lower(), max(0, seam - len(t) + 1), seam + len(t) - 1) != -1
                for t in signals
                if len(t) > 1
            ):
                continue
        rows.append((part["id"], len(text), counts, relevance, signals))
    n = max(1, sum("seam" not in p for p in passages))
    avg = max(1, total / n)
    # A token found exclusively across a boundary still occurs in one passage.
    idf = {}
    for token in terms:
        freq = max(df[token], 1)
        idf[token] = math.log1p((n - freq + 0.5) / (freq + 0.5))

    def bm25(row):
        norm = 1.2 * (0.25 + 0.75 * row[1] / avg)
        return sum(idf[t] * freq * 2.2 / (freq + norm) for t, freq in row[2].items())

    scores = Counter()
    for ranker in (bm25, lambda r: r[3]):
        # Equal scores share a rank. Do not privilege the first file on a tie.
        previous = None
        rank = 0
        for index, row in enumerate(sorted(rows, key=ranker, reverse=True), start=1):
            value = ranker(row)
            if not value:
                break
            if value != previous:
                rank, previous = index, value
            scores[row[0]] += 1 / (20 + rank)
    ordered = sorted(rows, key=lambda row: (-scores[row[0]], -row[3], row[0]))
    return [
        {"passage_id": pid, "score": round(scores[pid] * 10.5, 6), "terms": signals}
        for pid, _, _, _, signals in ordered[:limit]
    ]
