"""Read-only argument worksheets and strict quotation checking against confirmed copies."""

import re

from .p16_graph import _PARTY
from .p18_semantic import assess

PROFILES = (
    (
        "验收|交付|上线|签收",
        "交付与验收",
        "交付记录是否对应约定的版本、范围和验收方式？",
        "对照交付清单、签收记录、验收单与异议通知。",
    ),
    (
        "许可|授权|传播|肖像|声音|署名|著作权",
        "权利及使用范围",
        "授权人、作品、用途、期限与实际使用行为能否对应？",
        "核实权属链、授权原件和实际使用记录。",
    ),
    (
        "付款|支付|欠款|尾款|货款|租金|结算|抵扣",
        "款项归属与履行",
        "付款人与收款人、对应合同、期次及款项用途是否一致？",
        "逐笔对照原始流水、对账单与合同付款条件。",
    ),
    (
        "截图|聊天|录音|电子证据",
        "电子材料完整性",
        "能否确认账号归属、形成时间及前后文是否完整？",
        "核对原始设备、完整记录及提取过程。",
    ),
    (
        "工期|延期|迟延|逾期|送达|通知",
        "时间与因果关系",
        "约定节点、实际发生时间和变更原因能否相互印证？",
        "核对原始时间戳、变更文件及送达凭证。",
    ),
    (
        "",
        "事实与证明范围",
        "双方说法指向的主体、行为、标的和时间是否相同？",
        "补充原始材料及对方完整陈述。",
    ),
)
LAW = re.compile(r"《[^《》\n]{2,80}》\s*第[零一二三四五六七八九十百千〇\d、—至]+条")
NUMBER = re.compile(r"\d+(?:[.,，]\d+)*|[零一二三四五六七八九十百千万亿两]+(?:元|年|月|日|笔|份)")
STOP = "。！？!?；;\r\n"


def sentences(text, *, cut_left=False, cut_right=False):
    for match in re.finditer(r"[^。！？!?；;\r\n]+", text):
        if (not match.start() and cut_left) or (match.end() == len(text) and cut_right):
            continue
        body = match[0].strip()
        if not body:
            continue
        start = match.start() + len(match[0]) - len(match[0].lstrip())
        yield start, body


def diagnose(text, source):
    flags = []
    for label, pattern in [("主体", _PARTY), ("数字或日期", NUMBER), ("条文引用", LAW)]:
        if pattern.findall(text) != pattern.findall(source):
            flags.append(label)
    if re.findall("否认|未|不|无|已|尚|拟|主张|请求|判令|应当", text) != re.findall(
        "否认|未|不|无|已|尚|拟|主张|请求|判令|应当", source
    ):
        flags.append("否定、立场或履行状态")
    return flags or (["措辞或上下文"] if text != source else [])


def inspect_draft(draft, sources):
    """Never treat a substring, guessed reference or approximately equal number as verified."""
    rows = []
    for _, line in sentences(draft):
        m = re.fullmatch(r"([^\[\]]+?)\s*\[(S[1-9]\d{0,2})\]", line)
        key = m[2] if m else ""
        body = m[1].strip() if m else line
        source = sources.get(key)
        if not m:
            flags = ["每句末尾需要一个原句编号"]
        elif not source:
            flags = ["编号不在本次选段中"]
        elif body != source:
            flags = diagnose(body, source)
        else:
            flags = []
        rows.append(
            {
                "text": line,
                "key": key,
                "flags": flags,
                "matched": not flags,
                "semantic": assess(body, source) if source and flags else None,
            }
        )
        if len(rows) > 60:
            raise ValueError("每次最多核对 60 句。")
    if draft and not rows:
        raise ValueError("请填写需要核对的原句。")
    return rows


def reasoning_steps(topic, sections, sources):
    """Build conditional tests, preserving allegations separately from findings."""
    steps = []
    if sections["support"] and sections["oppose"]:
        contrast = {
            "交付与验收": "如果支持材料只能证明交付或试用，反向材料质疑验收，应分别核对交付与验收条件，不能从上线直接推定验收通过。",
            "权利及使用范围": "即使存在授权，也应把反向材料涉及的用途、地域和期间逐项与授权文字比对，标明超出或未明确的部分。",
            "款项归属与履行": "若一方有转出记录而另一方否认收款，先按流水号追查到账、退回及冲抵，再核对该笔款项归属。",
            "电子材料完整性": "若截图与另一方提供的记录有出入，先比较同一时段的原始连续记录，再判断节选是否改变语义。",
            "时间与因果关系": "先核对各时间点对应的是发出、到达还是生效，再判断反向材料能否改变原时间线。",
            "事实与证明范围": "分别列出两种说法成立所需的前提，确认双方是否在回答同一个问题，再核实尚未证明的环节。",
        }
        steps.append(contrast[topic])
    elif sections["support"] or sections["oppose"]:
        steps.append("目前只标注了单侧材料。请核对相反陈述及其来源，不能从未检出反证推定主张成立。")
    for key in sections["law"]:
        citation = LAW.search(sources[key])[0]
        steps.append(
            f"[{key}] {citation}仅识别到引文。核对原文与事发时版本，列出适用要件和例外，再逐项对应已核实事实。"
        )
    return steps


def outline(query, sources, roles, draft=""):
    if not roles.keys() <= sources.keys():
        raise ValueError("原句编号已变化，请重新选择。")
    sections = {
        name: [k for k in sources if roles.get(k) == name] for name in ("support", "oppose", "law")
    }
    if any(not LAW.search(sources[k]) for k in sections["law"]):
        raise ValueError("依据原句需包含法规全名及条号，请核实原文。")
    _, topic, question, followup = next(p for p in PROFILES if re.search(p[0], query))
    gaps = []
    for name, label in [
        ("support", "支持材料"),
        ("oppose", "反向材料"),
        ("law", "依据原文及适用版本"),
    ]:
        if not sections[name]:
            gaps.append(label)
    if len(roles) > 10:
        raise ValueError("一次最多标注 10 个原句，请聚焦一个争点。")
    comparisons = [
        {"left": a, "right": b, "differences": diagnose(sources[a], sources[b]) or ["同文重复"]}
        for a in sections["support"]
        for b in sections["oppose"]
    ]
    if any("目录摘要" in sources[k] for k in sections["law"]):
        gaps.append("目录摘要对应的完整条文")
    facts = [sources[k] for key in ("support", "oppose") for k in sections[key]]
    if len(set(facts)) != len(facts):
        gaps.append("重复引文的来源与独立性")
    checks = inspect_draft(draft, sources)
    if any(r["flags"] for r in checks):
        gaps.append("草稿中未匹配的句子")
    if gaps:
        conclusion = "暂缓形成意见，需核对" + "、".join(gaps) + "。"
    else:
        conclusion = "正反材料及依据已列出。请核实证据效力、适用条件和例外后，由律师形成意见。"
    return {
        "steps": reasoning_steps(topic, sections, sources),
        "comparisons": comparisons,
        "issue": query,
        "topic": topic,
        "question": question,
        "followup": followup,
        "sections": sections,
        "checks": checks,
        "gaps": gaps,
        "conclusion": conclusion,
    }


def counter_passages(query, passages, hits):
    """Recall possible denials omitted by role filtering. Never infer identity or liability."""
    from .dossier_analysis import _PROJECT, _amounts
    from .p16_graph import _CONTRACT, _ORDER

    topics = set(re.findall("货款|工程款|租金|服务费|违约金|借款|尾款", query))
    if (
        not hits
        or len(hits) >= 8
        or len(topics) != 1
        or not re.search("支付|收到|付款|已付|收款", query)
    ):
        return []
    topic = topics.pop()
    requested = set(_amounts(query))

    def signature(text):
        if topic not in text or not re.search("支付|收到|付款|已付|收款|未付|未收", text):
            return None
        amounts = list(_amounts(text))
        # A passage may mention several unrelated transfers in separate sentences.
        if len(amounts) != 1 or (requested and amounts[0] not in requested):
            return None
        scope = tuple(tuple(m[0] for m in p.finditer(text)) for p in (_CONTRACT, _ORDER, _PROJECT))
        if any(
            any(m[0] not in group for m in pat.finditer(query))
            for pat, group in zip((_CONTRACT, _ORDER, _PROJECT), scope, strict=True)
        ):
            return None
        if re.search("否认|未收到|未支付|未付|未收|没有收到", text):
            negative = True
        elif re.search("已(?:经)?(?:向.{1,20}?)?(?:支付|收到|付款|付|收款)", text):
            negative = False
        else:
            return None
        return amounts[0], scope, negative

    seen = {h["passage_id"] for h in hits}
    wanted = set()
    for pid in seen:
        for _, line in sentences(passages[pid - 1]["text"]):
            if sig := signature(line):
                wanted.add((*sig[:2], not sig[2]))
    if not wanted:
        return []
    extra = []
    for p in passages:
        if p["id"] in seen or topic not in p["text"]:
            continue
        if any(signature(line) in wanted for _, line in sentences(p["text"])):
            extra.append({"passage_id": p["id"]})
            if len(extra) >= min(2, 8 - len(hits)):
                break
    return extra
