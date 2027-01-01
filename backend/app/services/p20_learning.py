"""Local, reversible pairwise style learning. No example text is persisted or replayed."""

import copy
import hashlib
import math
import re
import secrets
from datetime import UTC, datetime
from unicodedata import normalize

from fastapi import HTTPException

from .dpo_data import _check_text, _identity

# Only these bounded, non-substantive style directions may enter a prompt.
_STYLES = (
    ("按序号分点陈述", "使用自然段衔接各要点"),
    ("不同要点分段书写", "将相关要点合并成段"),
    ("优先使用短句", "用完整复句连接相关内容"),
    ("用简短标题划分层次", "用正文过渡代替小标题"),
    ("使用正式的书面衔接语", "使用简明直接的衔接语"),
    ("精简重复措辞", "适当展开表述"),
)


_NUMBER = re.compile(r"(?:^|(?<=[。;:\n]))[ \t]*\(?[一二三四五六七八九十\d]+[.)、]")


def _features(text):
    text = normalize("NFKC", text).strip()
    # List markers and punctuation are layout, not evidence for a preference to expand.
    body = _NUMBER.sub("", text)
    n = len(re.sub(r"[\W_]+", "", body))
    sentences = len([s for s in re.split(r"[。!?；;\n]+", text) if s.strip()]) or 1
    return (
        min(1, len(_NUMBER.findall(text)) / 2),
        min(1, (sum(bool(s.strip()) for s in text.splitlines()) - 1) / 4),
        1 / (1 + n / sentences / 30),
        float(bool(re.search(r"(?m)^\s*(?:#{1,4} |【[^】\n]{1,20}】|[^,。:;\n]{2,10}:)", text))),
        min(1, len(re.findall(r"综上|据此|鉴于|基于上述|有鉴于此|综前所述|兹就|特此", text)) / 2),
        -math.log(1 + n) / 4,
    )


def _score(weights, row):
    return sum(a * b for a, b in zip(weights, row["delta"], strict=True))


def _fit(train):
    # Batch gradient ascent on regularized log P(edited preferred to original).
    w = [0.0] * len(_STYLES)
    for _ in range(80):
        grad = [-0.05 * x for x in w]
        for r in train:
            residual = 1 / (1 + math.exp(_score(w, r)))
            for i, x in enumerate(r["delta"]):
                grad[i] += residual * x / len(train)
        w = [a + 0.4 * b for a, b in zip(w, grad, strict=True)]
    # Evaluate only directions actually mapped into prompts.
    strongest = sorted(range(len(w)), key=lambda i: abs(w[i]), reverse=True)[:3]
    return [round(x, 6) if i in strongest and abs(x) >= 0.05 else 0 for i, x in enumerate(w)]


def _tips(w):
    return [pair[int(x < 0)] for pair, x in zip(_STYLES, w, strict=True) if x]


def _evaluate(versions, dev):
    for v in versions:
        wins = sum(_score(v["weights"], r) > 1e-8 for r in dev)
        yield {
            "id": v["id"],
            "trained": v["trained"],
            "tips": _tips(v["weights"]),
            "wins": wins,
            "eligible": wins * 2 > len(dev),
        }


def public_view(state: dict) -> dict:
    rows = state.get("samples", [])
    dev = [r for r in rows if r["split"] == "dev"]
    versions = list(_evaluate(state.get("versions", []), dev))
    active = next(
        (v["id"] for v in versions if v["id"] == state.get("active") and v["eligible"]), None
    )
    return {
        "samples": [{k: r[k] for k in ("id", "split", "at")} for r in rows],
        "train": len(rows) - len(dev),
        "dev": len(dev),
        "versions": versions,
        "active": active,
    }


def instructions(state: dict) -> str:
    view = public_view(state)
    for v in view["versions"]:
        if v["id"] == view["active"]:
            return (
                "写作风格偏好（服从当前模板，不改变事实、引证、风险提示和法律判断）请"
                + "，".join(v["tips"])
                + "。"
            )
    return ""


def _sample(state, p):
    if p.get("authorized") is not True or p.get("redacted") is not True:
        raise HTTPException(422, "请确认已获授权，并已人工复核脱敏。")
    if p.get("split") not in ("train", "dev"):
        raise HTTPException(422, "请指定训练或验证用途。")
    if len(state["samples"]) >= 200:
        raise HTTPException(409, "最多保留 200 对样本，请先撤销旧样本。")
    before, after = p.get("before"), p.get("after")
    try:
        _check_text(before)
        _check_text(after)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    salt = state.setdefault("salt", secrets.token_hex(16))
    keys = []
    for text in (before, after):
        key = re.sub(r"[\W_]+", "", _identity(text)).casefold()
        if not key:
            raise HTTPException(422, "请填写有正文内容的样本。")
        keys.append(hashlib.sha256((salt + key).encode()).hexdigest())
    if any(set(keys).intersection(r["keys"]) for r in state["samples"]):
        raise HTTPException(409, "已有相同或近似原稿、修改稿，请换用独立样本。")
    delta = [round(x - y, 6) for x, y in zip(_features(after), _features(before), strict=True)]
    if not any(delta):
        raise HTTPException(422, "未检测到写作风格变化，请核对分段、句式或措辞变化。")
    state["samples"].append(
        {
            "id": secrets.token_hex(8),
            "at": datetime.now(UTC).isoformat(),
            "split": p["split"],
            "keys": keys,
            "delta": delta,
            "authorized": True,
            "redacted": True,
        }
    )


def update(state: dict, payload: dict) -> dict:
    s = copy.deepcopy(state)
    rows = s.setdefault("samples", [])
    versions = s.setdefault("versions", [])
    action = payload.get("action")
    target = payload.get("id")
    if action == "add":
        _sample(s, payload)
    elif action == "train":
        train = [r for r in rows if r["split"] == "train"]
        if len(train) < 2 or len(rows) == len(train):
            raise HTTPException(422, "至少需要 2 对训练样本和 1 对独立验证样本。")
        if len(versions) >= 10:
            raise HTTPException(409, "最多保留 10 个版本，请先删除旧版本。")
        ids = [r["id"] for r in train]
        if any(ids == v["sources"] for v in versions):
            raise HTTPException(409, "这些训练样本已有版本。新增验证样本会自动重评，无需再训练。")
        weights = _fit(train)
        if not any(weights):
            raise HTTPException(422, "样本未形成稳定偏好，请补充风格一致的修改。")
        s["sequence"] = s.get("sequence", 0) + 1
        versions.append(
            {"id": s["sequence"], "sources": ids, "trained": len(train), "weights": weights}
        )
    elif action == "revoke":
        if not any(r["id"] == target for r in rows):
            raise HTTPException(404, "样本已不存在。")
        s["samples"] = [r for r in rows if r["id"] != target]
        s["versions"] = [v for v in versions if target not in v["sources"]]
    elif action in ("activate", "delete"):
        if type(target) is not int or not any(v["id"] == target for v in versions):
            raise HTTPException(404, "版本已不存在。")
        if action == "activate":
            if not any(v["eligible"] and v["id"] == target for v in public_view(s)["versions"]):
                raise HTTPException(409, "验证命中率需超过一半才能启用。")
            s["active"] = target
        else:
            s["versions"] = [v for v in versions if v["id"] != target]
    elif action == "disable":
        s["active"] = None
    else:
        raise HTTPException(422, "未知学习操作。")
    # Re-test the current version on every addition or revocation, never auto-activate.
    s["active"] = public_view(s)["active"]
    return s
