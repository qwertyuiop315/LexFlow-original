"""Offline, extractive reranking of legal quantities. Offsets index original code points."""

import re
import unicodedata
from datetime import date

from . import p13_evidence as old

_SENTENCE = re.compile(r"[^。！？!?；;\r\n]+")
_SEP = re.compile(r"、|(?<!\d)[，,]|[，,](?!\d)")
_NUM = r"(?:\d{1,3}(?:[,，]\d{3})+|\d+)(?:\.\d+)?"
_HAN = r"[零〇一二三四五六七八九十百千万亿两]{1,16}"
_DURATION = r"个?工作日|个月|年|月|日|天|小时"
_COUNT = r"千瓦时|立方米|平方米|公斤|吨|件|台|套|份|项|张|个|人|笔|次|名|家|辆|本|条|册|股|处|户|枚|批|箱|倍|页|部|行"
_AMOUNT = r"(?:[十百千]?[万亿]|[十百千])?余?元"
_VALUE = re.compile(
    rf"(?<![\d.第])(?<!\d[,，])(?:"
    rf"(?P<date>\d{{4}}年(?:\d{{1,2}}月(?:\d{{1,2}}日)?)?|\d{{4}}[-/]\d{{1,2}}[-/]\d{{1,2}})|"
    rf"(?P<amount>[+-]?(?:{_NUM}|{_HAN}){_AMOUNT})|"
    rf"(?P<ratio>{_NUM}[%％])|"
    rf"(?P<duration>(?:{_NUM}|{_HAN})(?:{_DURATION}))|"
    rf"(?P<count>(?:{_NUM}[千万亿]?|{_HAN})(?:{_COUNT})))"
)
_ORDER = re.compile(r"第[一二三四五六七八九十\d]+(?:笔|期|批|份|次)")
_STAGE = re.compile(r"一审|二审|再审|初审|终审|(?:民|知|刑|行|商)(?:初|终)\d+号")
_ACTOR = re.compile(
    r"【(?:自然人|企业|机构)_\d+】|[甲乙丙丁戊己A-Z](?:方|公司|企业|单位|厂|银行|平台)|被告人?|原告|被上诉人|上诉人|被申请人|申请人|承包方|发包方|出租方|承租方|买方|卖方|债权人|债务人|[\u4e00-\u9fff]某(?:某|[\u4e00-\u9fff](?=向|已|未|应|被|持有|支付|的|于|[，、]))?"
)
_EVENTS = (
    ("否认或未履行", r"否认|未(?:支付|交付|到账|缴纳)|尚未|没有(?:支付|交付)|未曾"),
    ("诉讼请求", r"主张|诉称|请求|索赔|诉请|要求赔偿|声称"),
    ("实际支付", old._PAID),
    ("实际收款", old._RECEIVED),
    ("裁判给付", old._ORDER + r"|获判|判决生效|判决发生法律效力"),
    ("约定", r"合同约定|约定|协议约定|应当?支付|应付"),
    ("签署", r"签约|签署|签订"),
    ("实际交付", r"实际交付|已交付|签收"),
    ("出具", r"出具"),
    ("公告", r"公告"),
    ("终止", r"终止"),
    ("登记", r"登记"),
    ("验收", r"验收"),
    ("受理", r"受理"),
    ("批准", r"批准|核准"),
    ("申请执行", r"申请强制执行|申请执行"),
    ("冻结", r"冻结"),
    ("提出申请", r"提出.{0,24}申请"),
    ("通知", r"发出.{0,12}通知"),
    ("合并", r"纳入|并入"),
    ("到期", r"到期|届满|截止|截至"),
    ("借款", r"借款|借入"),
    ("持股", r"持有|持股"),
    ("估算", r"预算|预计|估算"),
    ("评估", r"鉴定|评估"),
    ("处罚", r"罚款|罚金|处罚"),
    ("虚增", r"虚增"),
    ("缴费", r"缴费|补缴"),
    ("刑罚", r"拘役|缓刑|有期徒刑"),
    ("赔偿", r"赔偿|赔付"),
    ("购买", r"购买|交易价格"),
)
_EVENTS = tuple((label, re.compile(pattern)) for label, pattern in _EVENTS)
_MODAL = re.compile(
    "未曾|尚未|未支付|未收到|拒绝|未交付|不予|并非|未能|无证据|不支持|假设|如果|若|可能|否认|撤销|作废|未履行|据称|无从|待核|存疑|声称|否定|未获|未能|不曾|虚报|没有支付|没有收到|从未"
)
_BOUND = re.compile(
    "左右|上下|以上|以下|至多|至少|大约|不超过|超过|(?:^|[^签合])约(?:为|计|需)?[0-9]|预计|拟|余元|不足|不低于|近[0-9]"
)


def _clean(s):
    s = unicodedata.normalize("NFKC", s)
    return re.sub(
        r"[^0-9A-Za-z\u4e00-\u9fff]",
        "",
        s.replace("人民法院", "法院")
        .replace("的", "")
        .replace("合理维权", "维权")
        .replace("维权合理", "维权"),
    )


def _grams(s):
    return {s[i : i + n] for n in (2, 3, 4) for i in range(len(s) - n + 1)}


def _similarity(grams, text):
    s = _clean(text)
    return sum((len(t) - 1) for t in grams.intersection(_grams(s))) ** 0.5


def _stage(s):
    markers = list(_STAGE.finditer(s))
    if not markers:
        return ""
    v = markers[-1][0]
    return "一审" if "初" in v else "二审" if "终" in v else v


_ROLE = re.compile(
    r"【(?:自然人|企业|机构)_\d+】|[甲乙丙丁戊己A-Z](?:方|公司|企业|单位|厂|银行|平台)|被告人?|原告|买方|卖方|出租方|承租方|发包方|承包方|债权人|债务人"
)


def _actor(before, after):
    # Explicit roles take precedence over free-form names. Keep only a literal span.
    m = re.search(r"对([\u4e00-\u9fff]{2,16}?)(?:合计|分别|处以|予以|给予|罚款)", before)
    if m:
        return m[1]
    # In A 向 B 支付 X the payer precedes 向, not the closest party to X.
    for marker in ("向", "给", "支付给", "转给"):
        if marker in before:
            payers = _ACTOR.findall(before.rsplit(marker, 1)[0])
            if payers:
                return payers[-1]
    name = re.search(
        r"([\u4e00-\u9fff]某[\u4e00-\u9fff]{0,6}?公司)(?:已|实际|应|需|于|收到|被|将|为|支付|赔偿|持有|$)",
        before,
    )
    if name:
        return name[1]
    roles = _ACTOR.findall(before)
    if roles:
        return roles[-1]
    roles = _ACTOR.findall(after)
    return roles[0] if roles else ""


def _event(s):
    return next((label for label, pattern in _EVENTS if pattern.search(s)), "")


def _target(q):
    if re.search("何日|哪一天|哪天|哪年|何年|何月|日期|何时|几月几日|哪一日|时间|哪一年的", q):
        return "date"
    if re.search("比例|率是多少|百分之|多少股权|占比|多少%", q):
        return "ratio"
    if re.search("多少(?:亿|万|千)?元|多少(?:钱|人民币)|金额|价款|赔偿额|数额", q):
        return "amount"
    if re.search(rf"(?:多少|几)(?:{_DURATION})|多久|多长时间", q):
        return "duration"
    if re.search(rf"(?:多少|几)(?:{_COUNT})|数量", q):
        return "count"
    return ""


def _valid_date(s):
    nums = [int(n) for n in re.findall(r"\d+", s)]
    try:
        date(*(nums + [1] * (3 - len(nums))))
    except ValueError:
        return False
    return True


# The nearest noun matters more than a shared party or a generic legal verb.
# Suppress subordinate accounting line items for questions about a grand total.
_TOPICS = (
    "流动负债",
    "应收票据",
    "应收账款",
    "应付账款",
    "利润",
    "收入",
    "负债",
    "成本",
    "交易价格",
    "本金",
    "利息",
    "违约金",
    "定金",
    "保证金",
    "预付款",
    "尾款",
    "货款",
    "租金",
    "工资",
    "年费",
    "维权费用",
    "维权开支",
    "经济损失",
    "律师费",
    "受理费",
    "诉讼费",
    "罚金",
    "罚款",
    "交易金额",
    "合同价款",
    "安全验收",
    "环境保护验收",
    "占用费",
    "清偿率",
    "借款",
    "赔偿金",
    "补偿金",
    "出资额",
    "股权",
    "开支",
    "净资产",
    "有期徒刑",
    "拘役",
    "缓刑",
    "营业额",
    "滞纳金",
    "赔偿款",
    "补偿款",
    "授权期限",
    "许可期限",
)


def _topics(q):
    if re.search("合计|共计|总额|总计", q) and re.search("与|及|和|、", q):
        return ()
    topics = [x for x in _TOPICS if x in q]
    for match in re.finditer("([\u4e00-\u9fff]{2,8}损害)", q):
        phrase = match[1]
        if len(phrase) >= 6:
            topics.append(phrase[-6:])
    return tuple(t for t in topics if not any(t in other and t != other for other in topics))


def _admissible(q, target, f, context):
    if not target or f["kind"] != target:
        return False
    s = f["quote"]
    text = f["text"]
    local = f["clause"]
    if _MODAL.search(local):
        return False
    if f["approximate"]:
        return False
    if _BOUND.search(local) and not _BOUND.search(q):
        return False
    if target != "date" and any(year not in s for year in re.findall(r"\d{4}年", q)):
        return False
    if target == "date" and any(
        word in q and word not in local
        for word in ("出具", "公告", "受理", "终止", "验收", "签订", "签署", "申请强制执行")
    ):
        return False
    if _event(q) in ("实际支付", "实际收款", "约定") and _event(q) != f["event"]:
        return False
    if f["event"] == "诉讼请求" and not re.search("请求|主张|索赔|诉称|要求|申请|诉请", q):
        return False
    if "未履行" in q or re.search("未支付|未收到|未缴|尚欠|尚余", q):
        return False
    if "约定" in q and "约定" not in s:
        return False
    if _stage(q) and f["stage"] != _stage(q):
        return False
    prior_orders = _ORDER.findall(s[: f["start"] - f["quote_start"]])
    if any(name not in prior_orders[-1:] for name in _ORDER.findall(q)):
        return False
    if re.search(r"实际|实付|实缴|缴清|付清|已付|实际到账", q):
        if (
            not re.search(
                r"实际|确已|实付|实缴|已付|已收|缴清|付清|收讫|到账|银行流水|付款凭证", local
            )
            and f["event"] != "实际支付"
        ):
            return False
        if re.search("应于|应当|应付|拟|预计|请求|建议|否认|尚未|未曾|未支付|主张", local):
            return False
    if target == "date":
        if not _valid_date(text):
            return False
        if re.search("何日|哪一天|哪天|哪一日|几月几日|日期", q) and not re.search(
            r"日$|[-/]", text
        ):
            return False
        if "何月" in q and "月" not in text:
            return False
        if "截止" in q and not re.search(rf"(?:截止|到期|至|截至)[于为]?{re.escape(text)}", s):
            return False
    if target in {"duration", "count", "amount"}:
        requested = re.search(rf"(?:多少|几)({_AMOUNT}|{_DURATION}|{_COUNT})", q)
        if requested and not text.endswith(requested[1]):
            return False
    if target == "amount":
        if re.search("合计|总额|共计", q) and not re.search("合计|总额|共计|共[0-9]", local):
            return False
        if re.search("请求|索赔|诉请|主张", q) and f["event"] != "诉讼请求":
            return False
        if re.search("判赔|判令|获判|判决|裁定支付|获赔", q) and f["event"] != "裁判给付":
            return False
    subjects = _ROLE.findall(q)
    if (
        subjects
        and f["event"] in ("实际支付", "实际收款", "实际交付")
        and f["actor"] != subjects[0]
    ):
        return False
    if any(x not in s for x in subjects):
        return False
    if (
        subjects
        and f["actor"]
        and f["actor"] not in subjects
        and f["actor"] in _ACTOR.findall(local)
    ):
        return False
    if re.search("已支付|已交付|已经支付", q) and f["event"] not in ("实际支付", "实际交付"):
        return False
    for event in (
        "出具",
        "公告",
        "受理",
        "终止",
        "批准",
        "冻结",
        "纳入",
        "借款",
        "持有",
        "登记",
        "签订",
        "验收",
        "强制执行",
        "虚增",
    ):
        if event in q and event not in context:
            return False
    return True


def rank(question: str, evidence: dict[str, str]) -> list[dict]:
    """Return exact offsets for all quantities. Scores rank relevance, never probability."""
    if (
        not isinstance(question, str)
        or not 0 < len(question) <= 4096
        or not isinstance(evidence, dict)
        or len(evidence) > 128
        or any(
            not isinstance(k, str)
            or not re.fullmatch(r"E[1-9]\d{0,3}", k)
            or not isinstance(v, str)
            for k, v in evidence.items()
        )
        or sum(map(len, evidence.values())) > 2_000_000
    ):
        raise ValueError("请提供问题和带编号的有效材料。")
    q = re.split("不计|不含|不包括", question, maxsplit=1)[0]
    target = _target(q)
    grams = _grams(_clean(q))
    query_event = _event(q)
    stage = _stage(q)
    topics = _topics(_clean(q))
    anchors = _ORDER.findall(q)
    if query_event in ("实际支付", "实际收款", "实际交付") and any(
        re.search("否认|尚未|从未|未曾|未支付|未交付|没有支付", s) for s in evidence.values()
    ):
        # A contradiction in any selected excerpt prevents a one-statement answer.
        disputed = True
    else:
        disputed = False
    rows = []
    for key, doc in evidence.items():
        for sentence in _SENTENCE.finditer(doc):
            quote = sentence[0].strip()
            offset = sentence.start() + len(sentence[0]) - len(sentence[0].lstrip())
            matches = list(_VALUE.finditer(quote))
            if not matches:
                continue
            for idx, m in enumerate(matches):
                a, b = m.span()
                kind = m.lastgroup
                before = quote[max(0, a - 140) : a]
                after = quote[b : b + 96]
                left = _SEP.split(before)[-1]
                right = _SEP.split(after)[0]
                right = (
                    right[: max(0, matches[idx + 1].start() - b)]
                    if idx + 1 < len(matches)
                    else right
                )
                if kind == "date":
                    if not right and after.startswith(("，", ",")):
                        right = after[0] + re.split("，|、", after[1:])[0]
                    next_date = next(
                        (x.start() for x in matches[idx + 1 : idx + 20] if x.lastgroup == "date"),
                        len(quote),
                    )
                    right = right[: next_date - b]
                local = left[-44:] + m[0] + right[:64]
                nearby = before + m[0] + after
                event = _event(local)
                prior = _event(before[-70:])
                if not event and prior in ("裁判给付", "约定", "诉讼请求", "评估"):
                    event = prior
                level = _stage(before) or _stage(local)
                if (
                    not level
                    and "判决生效" in before
                    and re.search("二审宣判后|驳回.{0,40}上诉", doc[offset + b : offset + b + 180])
                ):
                    level = "二审"
                actor = _actor(left, right) or _actor(before, "")
                score = (
                    3 * _similarity(grams, local)
                    + _similarity(grams, nearby)
                    + (0.5 if actor and actor in q else 0)
                )
                # Sparse sub-clause match gets priority over shared party names.
                topic_hit = any(t in _clean(local) for t in topics)
                if topic_hit:
                    score += 14
                if kind == "date" and query_event and query_event in local:
                    score += 13
                if target:
                    score += 6 if target == kind else -10
                if stage:
                    score += 5 if stage == level else -4
                if query_event:
                    score += 3 if query_event == event else 0
                if kind == "date":
                    if "截止" in q and re.search("至$|截止$|截至$", left):
                        score += 10
                    if "出具" in q and right.startswith("出具"):
                        score += 10
                if any(x in local for x in anchors):
                    score += 4
                if re.search("实际|已付|已收|已缴", q) and _MODAL.search(local):
                    score -= 8
                f = {
                    "key": key,
                    "start": offset + a,
                    "end": offset + b,
                    "text": m[0],
                    "quote": quote,
                    "quote_start": offset,
                    "quote_end": offset + len(quote),
                    "actor": actor,
                    "event": event,
                    "stage": level,
                    "score": float(round(score, 5)),
                    "kind": kind,
                    "clause": local,
                }
                f["approximate"] = bool(
                    re.search(
                        r"不超过$|不低于$|高于$|少于$|至少$|至多$|大于$|(?:大约|约为|(?<![签合])约|将近|接近|超过|不足|逾|近)$",
                        before.rstrip(),
                    )
                    or re.match(r"以上|以下|左右|上下|许", after.lstrip())
                    or "余" in m[0]
                    or (kind != "date" and old.incomplete_quantity(before, after))
                )
                specific = (
                    not topics
                    or topic_hit
                    or (target == "date" and any(t in _clean(quote) for t in topics))
                )
                event_hit = query_event and query_event == event
                deadline_hit = (
                    kind == "date"
                    and "截止" in q
                    and _similarity(grams, nearby) >= 1.4
                    and re.search("至$|截止$|截至$", left)
                )
                f["supported"] = bool(
                    not disputed
                    and specific
                    and _admissible(q, target, f, nearby)
                    and (_similarity(grams, local) >= 1.4 or topic_hit or event_hit or deadline_hit)
                )
                rows.append(f)
    return sorted(rows, key=lambda f: (-f["score"], int(f["key"][1:]), f["start"]))


def _fee_offset(q, evidence):
    # A small text slot. Both sides of the offset must be found in the same clause.
    ask = re.fullmatch(
        r"(.{1,20})(?:投入|垫付|支付)的(?:哪项|什么|何种)费用(?:折抵|抵扣)了?(?:部分)?([^？?]{2,20})[？?]?",
        q,
    )
    if not ask:
        return None
    pattern = re.compile(
        re.escape(ask[1])
        + r"(?:投入|垫付|支付)的([\u4e00-\u9fff]{2,12}费)(?:折抵|抵扣)了?(?:部分)?"
        + re.escape(ask[2])
    )
    hits = [
        (m[1], k)
        for k, v in evidence.items()
        for s in _SENTENCE.findall(v)
        if not _MODAL.search(s)
        for m in pattern.finditer(s)
    ]
    if len(hits) == 1:
        return hits[0][0] + "[" + hits[0][1] + "]"
    return "材料不足"


def answer(question: str, evidence: dict[str, str]) -> str:
    rows = rank(question, evidence)
    if re.search("相差|差额|减去|扣除|多多少|间隔|连续授权合计", question):
        return "材料不足"
    fee = _fee_offset(question, evidence)
    if fee:
        return fee
    candidates = [r for r in rows if r["supported"]]
    if not candidates:
        return "材料不足"
    best = candidates[0]
    if any(r["text"] != best["text"] and best["score"] - r["score"] <= 1.5 for r in candidates[1:]):
        return "材料不足"
    return best["text"] + "[" + best["key"] + "]"
