"""Small closed language for offline, source-bound arithmetic proposals."""

import re
from decimal import Decimal, localcontext

from . import p15_facts, p15_reason
from .p12_governance import digest

DENY = "材料不足"
OPS = {"sum": "ADD", "difference": "GAP", "subtract": "SUB"}


def intent(question):
    if re.search("工作日|利率|复利|滞纳金|法定期限|百分之|汇率|可能|估算", question):
        return None
    plan = p15_reason.plan(question)
    if not plan or plan[0] not in OPS:
        return None
    op, unit = plan
    if unit in ("天", "个月") and op != "difference":
        return None
    return OPS[op], unit


def catalog(row):
    q = row["question"]
    plan = intent(q)
    if not plan:
        return []
    items = []
    for f in p15_facts.rank(q, row["evidence"]):
        key = f["key"]
        a = f["start"]
        b = f["end"]
        s = row["evidence"][key]
        if f["approximate"] or s[a:b] != f["text"]:
            continue
        try:
            p15_reason.calculate(f["text"], f["text"], "difference", plan[1])
        except ValueError:
            continue
        before = re.split("[。；！？]", s[max(0, a - 100) : a])[-1]
        after = re.split("[。；！？]", s[b : b + 85])[0]
        if re.search(
            "(?:未付|拟付|未支付|拟支付|拟于|假设|预计|尚未|否认|少于|至少|约为|不超过|左右|建议|不予|不低于|并未|美元|港币|日元|欧元|外币|[0-9.,，+负-]$)",
            before.rstrip(),
        ) or re.match("以上|以下|左右|余|至[0-9]", after):
            continue
        if (
            re.search("实际支付|已付|已支付", q)
            and plan[0] == "ADD"
            and not re.search("实付|实际支付|已付|已支付|实际缴纳", before)
        ):
            continue
        contracts = set(re.findall("[甲乙丙丁]合同", q))
        context = before + "【" + f["text"] + "】" + after
        if contracts and not contracts.intersection(re.findall("[甲乙丙丁]合同", context)):
            continue
        actors = set(re.findall(r"[\u4e00-\u9fff]{2}公司|[甲乙丙丁]方", q))
        if actors and not any(t in context for t in actors):
            continue
        if "经济损失" in q and "经济损失" not in context and re.search("维权|合理费用", context):
            continue
        items.append({"key": key, "start": a, "end": b, "text": s[a:b], "context": context})
    return sorted(items, key=lambda f: (int(f["key"][1:]), f["start"]))


def prompt(row):
    facts = catalog(row)
    if not 2 <= len(facts) <= 40:
        return None
    op, unit = intent(row["question"])
    lines = [f"{i} {f['key']} {f['context']}" for i, f in enumerate(facts, 1)]
    return (
        "问题 "
        + row["question"]
        + "\n运算 "
        + op
        + " 单位 "
        + unit
        + "\n候选编号、证据、原文\n"
        + "\n".join(lines)
    )


def execute(row, proposal):
    def reject(reason):
        return {"answer": DENY, "reason": reason, "operands": [], "source_sha256": digest(row)}

    if not isinstance(proposal, str) or len(proposal) > 64:
        return reject("syntax")
    proposal = proposal.strip()
    if proposal == "STOP":
        return reject("abstention")
    if not re.fullmatch(r"(ADD|SUB|GAP)(?: [1-9][0-9]?){2,6}", proposal):
        return reject("syntax")
    task = intent(row["question"])
    op, *args = proposal.split()
    if not task or op != task[0]:
        return reject("intent")
    unit = task[1]
    q = row["question"]
    if (op == "GAP" and len(args) != 2) or len(set(args)) != len(args):
        return reject("arity")
    count = re.search("([两二三四五六])(?:笔|项|次|份)", q)
    if count and len(args) != dict(zip("两二三四五六", [2, 2, 3, 4, 5, 6], strict=True))[
        count[1]
    ] + int(op == "SUB"):
        return reject("arity")
    facts = catalog(row)
    if len(facts) > 40 or any(int(i) > len(facts) for i in args):
        return reject("range")
    chosen = [facts[int(i) - 1] for i in args]
    required = set(re.findall(r"[\u4e00-\u9fff]{2}公司|[甲乙丙丁](?:方|合同)", q))
    if any(not any(term in x["context"] for x in chosen) for term in required):
        return reject("scope")
    if len({row["documents"][x["key"]] for x in chosen}) != 1:
        return reject("document")
    if len({x["context"] for x in chosen}) != len(chosen):
        return reject("duplicate")
    for i, x in enumerate(chosen):
        s = row["evidence"][x["key"]]
        if s[x["start"] : x["end"]] != x["text"]:
            return reject("source")
        if any(
            y["key"] == x["key"] and max(x["start"], y["start"]) < min(x["end"], y["end"])
            for y in chosen[:i]
        ):
            return reject("overlap")
        if op == "SUB" and re.search("扣除已付|减去已付", q):
            paid = bool(re.search("已付|实付|已支付|实际支付", x["context"].split("【")[0]))
            if paid != (i > 0):
                return reject("event")
    if (
        "一审" in q
        and "二审" in q
        and any(not any(stage in x["context"] for x in chosen) for stage in ("一审", "二审"))
    ):
        return reject("stage")
    if unit in ("天", "个月"):
        value = p15_reason.calculate(chosen[0]["text"], chosen[1]["text"], "difference", unit)
    else:
        with localcontext() as ctx:
            ctx.prec = 80
            first, *rest = [p15_reason._read(x["text"], unit) for x in chosen]
            total = sum(rest, Decimal(0))
            result = first + total if op == "ADD" else first - total
            if op == "GAP":
                result = abs(result)
            if result < 0 and re.search("还剩|尚欠|余额|多多少", q):
                return reject("negative")
            value = format(result.normalize(), "f") + unit
    refs = sorted({x["key"] for x in chosen}, key=lambda k: int(k[1:]))
    return {
        "answer": value + "".join(f"[{k}]" for k in refs),
        "reason": "review_required",
        "source_sha256": digest(row),
        "operands": [{k: x[k] for k in ("key", "start", "end", "text")} for x in chosen],
        "operation": op,
        "unit": unit,
    }
