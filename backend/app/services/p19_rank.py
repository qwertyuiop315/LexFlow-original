"""Structural evidence ranking with family-wise abstention and auditable votes."""

import math
import re
from dataclasses import dataclass
from itertools import product

from app.services.p12_governance import digest
from app.services.p18_rank import decide as baseline
from app.services.p18_rank import norm

# Only score explicit conflicts. Lack of a reporting verb is never a conflict.
SIGNALS = (
    "主体不符",
    "给付或收受方向不同",
    "行为阶段不同",
    "许可主体或授权行为不符",
    "款项种类不同",
)
PAYMENTS = (
    "租金",
    "押金",
    "货款",
    "运费",
    "保证金",
    "定金",
    "预付款",
    "尾款",
    "质保金",
    "咨询费",
    "服务费",
    "违约金",
    "借款",
    "利息",
)
RECEIVE = re.compile("收到|收悉|签收|收取|收款|已收|到账|入账|获付|收讫")
SEND = re.compile("支付|汇出|付款|汇款|转出|转账|付给")
GRANT = re.compile("许可|同意|允许|授权|授予|准许|批准|获准|准予|准用|准其|获批|拒绝|不准|禁止")
ACT = re.compile(
    "归还|交付|提交|签收|领取|出席|发送|出版|发布|收取|收到|支付|退还|返还|删除|撤回|封禁|解除|转让|交还|签署|验收|开业|移交|寄出|借出|出租"
)
ROUTE = re.compile(
    r"^([\u4e00-\u9fff]{2,10}?)(?:已经|尚未|未|已)?向([\u4e00-\u9fff]{2,10}?)(?:成功|已经|已)?(?:支付|转账|汇款|交付|退还)"
)


def signals(claim, text):
    q, t = norm(claim), norm(text)
    # Limit subject checks to simple subject-verb claims, not a quotation or a document description.
    verb = ACT.search(q)
    subject = (
        re.sub(r"(已经|已|尚未|未|一次性|分期|全部|首次|直接|本人|亲自)+$", "", q[: verb.start()])
        if verb
        else ""
    )
    actor = bool(
        2 <= len(subject) <= 5
        and re.fullmatch(r"[\u4e00-\u9fff]+", subject)
        and not re.search("向|将|由|的|在|于|曾|从", subject)
        and subject not in t
        and re.match(
            r"^(?!本人|对方|当事人|其已|已经|尚未|没有|未曾|仍未)[\u4e00-\u9fff]{2,5}(?:已经|已|未|尚未|称已)?"
            + re.escape(verb[0]),
            t,
        )
    )
    route = ROUTE.match(q)
    reverse = bool(
        route
        and re.search(re.escape(route[2]) + r"(?:已|尚未|未|已经)?向" + re.escape(route[1]), t)
    )
    if RECEIVE.search(q) and not SEND.search(q) and SEND.search(t) and not RECEIVE.search(t):
        reverse = reverse or bool(
            subject
            and re.search(
                re.escape(subject) + r"(?:已|尚未|未|已经)?(?:支付|汇出|付款|转出|付给)", t
            )
        )
    stage = bool(
        RECEIVE.search(q)
        and not RECEIVE.search(t)
        and re.search("寄出|发出|交寄|寄送|发件|投递|发运", t)
    )
    grant = GRANT.search(q)
    permission = False
    if grant and grant[0] not in ("拒绝", "不准", "禁止"):
        permission = not GRANT.search(t) and bool(
            re.search("印有|使用|展出|刊登|出版|印刷|展示|制作|印制|印在", t)
        )
        giver = re.sub(r"(书面|已经|已|明确)+$", "", q[: grant.start()])
        if (
            re.fullmatch(r".某|甲方|乙方|.{2,5}(?:公司|社|厂)", giver)
            and re.match(r"^.{2,6}?(?:许可|允许|同意|授权)", t)
            and not t.startswith(giver)
            and giver not in t[: GRANT.search(t).start()]
        ):
            permission = True
    a, b = ({kind for kind in PAYMENTS if kind in s} for s in (q, t))
    return tuple(map(int, (actor, reverse, stage, permission, bool(a and b and a.isdisjoint(b)))))


@dataclass(frozen=True)
class Ranker:
    weights: tuple[float, ...]
    minimum_contrast: tuple[float, ...]
    families: int
    pairs: int
    training: str

    def explain(self, claim, text):
        flags = signals(claim, text)
        penalty = round(math.sumprod(self.weights, flags), 8)
        # A feature must also separate direct evidence when any one family is omitted.
        veto = any(
            bit and lower > 0 for bit, lower in zip(flags, self.minimum_contrast, strict=True)
        )
        return {
            "conflicts": [s for s, f in zip(SIGNALS, flags, strict=True) if f],
            "penalty": penalty,
            "veto": veto,
        }


def fit(rows):
    groups = {}
    seen = {}
    claims = {}
    owners = {}
    for row in rows:
        ref = row["rubric"]
        if ref["split"] != "fit":
            raise ValueError("不得使用留出题训练")
        family = ref["family"]
        claim = row["question"]
        direct = set(ref["support"] + ref["oppose"])
        if set(ref["support"]) & set(ref["oppose"]):
            raise ValueError("材料立场冲突")
        if not direct or not direct < set(row["evidence"]):
            raise ValueError("缺少正例或难负例")
        if owners.setdefault(norm(claim), family) != family:
            raise ValueError("主张跨题族重复")
        if claims.setdefault(family, norm(claim)) != norm(claim):
            raise ValueError("同题族的主张不一致")
        pos, neg = groups.setdefault(family, ({}, {}))
        for k, t in row["evidence"].items():
            key = (norm(claim), norm(t))
            label = (family, k in direct)
            if seen.setdefault(key, label) != label:
                raise ValueError("跨族或标签冲突")
            (pos if k in direct else neg)[key] = signals(claim, t)
    if len(groups) < 3:
        raise ValueError("题族不足")
    contrasts = []
    pairs = 0
    for pos, neg in groups.values():
        n = len(pos) * len(neg)
        pairs += n
        contrasts.append(
            tuple(
                sum(b[i] - a[i] for a, b in product(pos.values(), neg.values())) / n
                for i in range(len(SIGNALS))
            )
        )
    # Compare each negative with direct evidence in the same family. Equal family weights.
    weights = []
    minimum = []
    for i, diffs in enumerate(zip(*contrasts, strict=True)):
        weight = math.fsum(diffs) / len(diffs)
        lower = min((math.fsum(diffs) - d) / (len(diffs) - 1) for d in diffs)
        collision = any(x[i] for pos, _ in groups.values() for x in pos.values())
        weights.append(round(max(0.0, weight), 8))
        minimum.append(0.0 if collision else round(lower, 8))
    return Ranker(tuple(weights), tuple(minimum), len(groups), pairs, digest(rows))


def decide(claim, evidence, forward, reverse, model):
    _, trace = baseline(claim, evidence, forward, reverse)
    sides = {"A": [], "B": []}
    for k, detail in trace.items():
        info = model.explain(claim, evidence[k])
        detail.update(info)
        if info["veto"]:
            detail["reasons"].append("跨题族一致的结构冲突")
        if not detail["reasons"]:
            sides[forward[k]].append(k)
    ok = bool(sides["A"] and sides["B"])
    return {
        "support": sides["A"] if ok else [],
        "oppose": sides["B"] if ok else [],
        "abstain": not ok,
    }, trace
