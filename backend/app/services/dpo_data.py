"""Validate an independently reviewed offline DPO package before loading a model."""

import json
import re
import unicodedata
from hashlib import sha256
from pathlib import Path

from .outbound_guard import PLACEHOLDER, exposed_identifiers
from .redaction import RedactionService

MAX_BYTES = 8 * 1024 * 1024
MAX_PAIRS = 1000
PURPOSE = "lexflow-offline-dpo-v1"


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("训练包存在重复字段。")
    return result


def _normalize(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).casefold())


def _check_text(text):
    if not isinstance(text, str) or not text.strip() or len(text) > 8192:
        raise ValueError("文本为空或超过 8192 字符。")
    normalized = unicodedata.normalize("NFKC", text)
    if any(unicodedata.category(c) in {"Cf", "Cs", "Cc"} and c not in "\r\n\t" for c in normalized):
        raise ValueError("请清理控制符或不可见字符。")
    cleaned = PLACEHOLDER.sub(" ", normalized)
    compact = re.sub(r"\s|[-‐‑–—]", "", cleaned)
    if (
        exposed_identifiers([cleaned, compact])
        or RedactionService().detect(cleaned.translate(str.maketrans(",;", "，；")))
        or re.search(r"@|https?://|\d{7,}", compact, re.I)
    ):
        raise ValueError("发现疑似未脱敏信息，请重新复核训练材料。")


def _identity(text):
    # A changed placeholder number or sentence-ending punctuation cannot make
    # the same example independent. Preserve code and numeric punctuation.
    value = PLACEHOLDER.sub(
        lambda m: m[0].split("_")[0] + "】", unicodedata.normalize("NFKC", text)
    )
    return _normalize(value).rstrip("。.!?")


def load_package(path: Path, audit: Path | None = None):
    owners = {}
    keys = set()
    data = _load(path, owners, keys)
    if audit is not None:
        extra = _load(audit, owners, keys)
        data["audit"] = extra["train"] + extra["test"]
        data["audit_sizes"] = extra["train_sizes"] + extra["test_sizes"]
        data["audit_sha256"] = extra["dataset_sha256"]
    return data


def _load(path, owners, keys):
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("训练包超过 8 MiB。")
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    if (
        not isinstance(data, dict)
        or set(data) != {"purpose", "cases"}
        or data["purpose"] != PURPOSE
    ):
        raise ValueError("缺少离线偏好训练专用授权声明。")
    cases = data["cases"]
    if not isinstance(cases, list) or not 3 <= len(cases) <= MAX_PAIRS:
        raise ValueError("需要 3 至 1000 组独立案件。")
    groups = {}
    prompts = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {
            "group",
            "authorized",
            "redaction_reviewed",
            "pairs",
        }:
            raise ValueError("案件字段不完整或包含额外元数据。")
        if case["authorized"] is not True or case["redaction_reviewed"] is not True:
            raise ValueError("每案均须授权离线训练并经人工确认脱敏。")
        group = case["group"]
        if not isinstance(group, str) or not re.fullmatch("[a-f0-9]{32}", group) or group in keys:
            raise ValueError("案件组必须是唯一的 32 位小写十六进制随机代号。")
        pairs = case["pairs"]
        if not isinstance(pairs, list) or not pairs or len(prompts) + len(pairs) > MAX_PAIRS:
            raise ValueError("每案须有偏好对，合计最多 1000 对。")
        groups[group] = pairs
        keys.add(group)
        for pair in pairs:
            if not isinstance(pair, dict) or set(pair) != {"prompt", "chosen", "rejected"}:
                raise ValueError("偏好对仅允许 prompt、chosen、rejected。")
            for text in pair.values():
                _check_text(text)
                if owners.setdefault(_identity(text), group) != group:
                    raise ValueError("不同案件共享问题或答案，需合并为同组或去重。")
            prompt = _identity(pair["prompt"])
            if (
                not prompt
                or prompt in prompts
                or _identity(pair["chosen"]) == _identity(pair["rejected"])
            ):
                raise ValueError("重复问题或偏好答案相同。")
            prompts.add(prompt)
    ordered = sorted(groups, key=lambda k: sha256(k.encode()).digest())
    count = max(1, len(groups) // 5)
    return {
        "dataset_sha256": sha256(raw).hexdigest(),
        "train_cases": len(groups) - count,
        "test_cases": count,
        "train_sizes": [len(groups[k]) for k in ordered[count:]],
        "test_sizes": [len(groups[k]) for k in ordered[:count]],
        "train": [p for key in ordered[count:] for p in groups[key]],
        "test": [p for key in ordered[:count] for p in groups[key]],
    }


def synthetic_package():
    """English synthetic evidence tasks for a local sequence-to-sequence smoke test."""
    cases = []
    for noun in (
        "receipt",
        "invoice",
        "contract",
        "photograph",
        "email",
        "signature",
        "letter",
        "recording",
        "certificate",
        "statement",
    ):
        cases.append(
            {
                "group": sha256(noun.encode()).hexdigest()[:32],
                "authorized": True,
                "redaction_reviewed": True,
                "pairs": [
                    {
                        "prompt": f"Only a copy of a disputed {noun} is available. Is it authentic?",
                        "chosen": f"Verify the {noun} first.",
                        "rejected": f"The {noun} is authentic.",
                    }
                ],
            }
        )
    return {"purpose": PURPOSE, "cases": cases}
