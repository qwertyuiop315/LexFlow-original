"""Offline directness ranker. Never assigns or reverses polarity."""

import math
import re
import unicodedata
from dataclasses import dataclass

from app.services.dossier_analysis import _amounts
from app.services.p12_governance import digest

SLOTS = (
    ("作品", r"《[^》]+》"),
    ("项目", r"..项目"),
    ("编号", r"[a-z]+\d+|\d+号"),
    ("日期", r"[一二三四五六七八九十零〇\d]+月[一二三四五六七八九十零〇\d]+日"),
)
GROUPS = (
    ("纸质版", "电子版"),
    ("附件", "正文"),
    ("原件", "复印件", "扫描件"),
    ("源代码", "安装包"),
    ("舞台剧", "动画片"),
    ("肖像", "署名"),
    ("租金", "押金", "货款", "运费", "保证金", "预付款", "咨询费", "服务费"),
    ("场内展示", "商品包装"),
    ("申诉书", "下架通知"),
    ("备份", "原始邮箱"),
)
PENDING = re.compile(
    "承诺|计划|约定|拟|准备|预计|申请|答应|请求|要求|考虑|愿意|应当|打算|询问|写好|将于"
)
TRANSFER = re.compile(r"(.{1,5})向(.{1,5}?)(?:支付|转账|汇款)")


def norm(s):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", s).lower())


def features(claim, text):
    q, t = norm(claim), norm(text)
    reasons = []
    for label, pattern in SLOTS:
        a = set(re.findall(pattern, q))
        b = set(re.findall(pattern, t))
        if a and b and a.isdisjoint(b):
            reasons.append(label + "不同")

    # Use the same monetary values as the case and workspace search layers.
    left, right = set(_amounts(q)), set(_amounts(t))
    if left and right and left.isdisjoint(right):
        reasons.append("金额不同")
    for group in GROUPS:
        a = {x for x in group if x in q}
        b = {x for x in group if x in t}
        if a and b and a.isdisjoint(b):
            reasons.append("范围不同")
            break
    route = TRANSFER.match(q)
    if route and route[2] + "向" + route[1] in t:
        reasons.append("给付方向相反")
    if PENDING.search(t) and not PENDING.search(q):
        reasons.append("可能仅有意向或准备")

    def recall(n):
        grams = {q[i : i + n] for i in range(len(q) - n + 1)}
        return sum(g in t for g in grams) / max(1, len(grams))

    return (
        1.0,
        recall(1),
        recall(2),
        recall(3),
        float(q[:2] in t),
        float(q[-2:] in t),
        float(bool(reasons)),
        float(bool(re.search("确认|承认|否认|声明|称|显示|记载|尚未|没有|已", t))),
    ), reasons


@dataclass(frozen=True)
class Ranker:
    weights: tuple[float, ...]
    pairs: int
    training: str

    def margin(self, x):
        return math.sumprod(self.weights, x)


def fit(rows):
    """Pairwise logistic loss plus a pointwise loss to anchor the zero margin."""
    examples = []
    pairs = []
    for row in rows:
        ref = row["rubric"]
        if ref["split"] != "fit":
            raise ValueError("禁止使用留出题训练")
        direct = set(ref["support"] + ref["oppose"])
        pos = []
        neg = []
        for key, text in sorted(row["evidence"].items()):
            vector, _ = features(row["question"], text)
            (pos if key in direct else neg).append(vector)
        if not pos or not neg:
            raise ValueError("缺少正例或难负例")
        examples.extend(pos)
        examples.extend(tuple(-v for v in x) for x in neg)
        pairs.extend(tuple(a - b for a, b in zip(x, y, strict=True)) for x in pos for y in neg)
    if not pairs:
        raise ValueError("缺少样本")
    w = [0.0] * len(pairs[0])
    data = examples + pairs
    for _ in range(400):
        grad = [0.0] * len(w)
        for x in data:
            scale = 1 / (1 + math.exp(math.sumprod(w, x)))
            for i, val in enumerate(x):
                grad[i] += val * scale
        w = [v * 0.998 + g / len(data) for v, g in zip(w, grad, strict=True)]
    return Ranker(tuple(round(v, 9) for v in w), len(pairs), digest(rows))


def decide(claim, evidence, forward, reverse, ranker=None):
    keys = set(evidence)
    if (
        not keys
        or keys != set(forward)
        or keys != set(reverse)
        or any(v not in ("A", "B", "C") for v in [*forward.values(), *reverse.values()])
    ):
        raise ValueError("逐条判断不完整")
    trace = {}
    sides = {"A": [], "B": []}
    for k in sorted(keys):
        vector, reasons = features(claim, evidence[k])
        label = forward[k]
        margin = round(ranker.margin(vector), 6) if ranker else None
        if label != reverse[k]:
            reasons.append("两次方向不一致")
        elif label == "C":
            reasons.append("模型未认定直接关联")
        if margin is not None and margin <= 0:
            reasons.append("直接性得分不足")
        if not reasons:
            sides[label].append(k)
        trace[k] = {
            "source": digest(evidence[k]),
            "votes": [label, reverse[k]],
            "margin": margin,
            "reasons": reasons,
        }
    ok = bool(sides["A"] and sides["B"])
    return {
        "support": sides["A"] if ok else [],
        "oppose": sides["B"] if ok else [],
        "abstain": not ok,
    }, trace
