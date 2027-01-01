"""Separate cross-matter learning opt-in. No access to dossiers or the feedback store."""

import hmac
import os
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import p12_governance as base
from .p12_governance import _fields, _identifier, _instant, _key, _windows, digest

POLICY = "lexflow-p14-cross-case-preference-v1"
PIN = "LEXFLOW_P14_TRUST_SHA256"
ROLES = {
    "authority": "核实逐案另行授权跨案件离线偏好训练",
    "privacy": "已逐项复核问题、证据及正反答案脱敏",
    "legal": "已逐项复核证据、拒答及律师偏好方向",
}
ERRORS = ("fact", "citation", "abstention", "sequence", "role")
IDS = ("id", "source_id", "family_id", "authorization_id")


def trust_keys(trust):
    _fields(trust, {"purpose", "keys", "revoked"})
    pin = os.getenv(PIN, "")
    if (
        trust["purpose"] != POLICY
        or not re.fullmatch(r"[a-f0-9]{64}", pin)
        or not hmac.compare_digest(pin, digest(trust))
    ):
        raise ValueError("管理员独立固定的公钥及撤销清单摘要缺失或不一致。")
    keys = trust["keys"]
    _fields(keys, set(ROLES))
    if any(
        not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key) for key in keys.values()
    ) or len(set(keys.values())) != len(ROLES):
        raise ValueError("授权人及法律、隐私复核人必须使用独立的 Ed25519 公钥。")
    if not isinstance(trust["revoked"], list):
        raise ValueError("缺少撤销清单。")
    for value in trust["revoked"]:
        _identifier(value)
    return keys


def _shape(text):
    return re.sub(r"\d+", "#", _key(text))


def _check_near(rows, cases):
    # Normalise changed amounts and dates. Index only evaluation and development
    # fragments; a match flags the entire batch for a human to resolve.
    held = set()
    short_numeric = set()
    for case in cases:
        for text in (case["question"], *case["evidence"].values()):
            key = _shape(text)
            held.update(_windows(key, 16))
            # Short claims can fit entirely below the sliding window threshold.
            if 6 <= len(key) < 16 and "#" in key:
                short_numeric.add(key)
    dev = set()
    seen = set()
    for row in sorted(rows, key=lambda r: r["split"]):
        lines = row["prompt"].splitlines()
        # Evidence ordering and its numbering are immaterial to leak detection.
        shape = (tuple(sorted(_shape(part) for part in lines[1:-2])), _shape(lines[-1]))
        if shape in seen:
            raise ValueError("问题及材料仅改变数字或标点，须重新审查偏好方向。")
        seen.add(shape)
        for text in (
            *lines[1:-2],
            lines[-1],
            row["chosen"],
            row["rejected"],
        ):
            normalized = _shape(text)
            grams = set(_windows(normalized, 16))
            if not grams.isdisjoint(held) or any(key in normalized for key in short_numeric):
                raise ValueError("材料与留出评测存在连续近重复片段。")
            if row["split"] == "dev":
                dev.update(grams)
            elif not grams.isdisjoint(dev):
                raise ValueError("训练和开发集存在连续近重复片段。")


def prepare(data, trust, cases, validate_pair):
    """Return a review request and model-facing rows. Neither is an approval."""
    keys = trust_keys(trust)
    _fields(data, {"purpose", "synthetic", "valid_from", "valid_until", "rows"})
    if data["purpose"] != POLICY or type(data["synthetic"]) is not bool:
        raise ValueError("需要独立的跨案件离线学习授权。")
    start, end = _instant(data["valid_from"]), _instant(data["valid_until"])
    if not start <= datetime.now(UTC) < end or end - start > timedelta(days=365):
        raise ValueError("学习授权未生效、已到期或跨度超过一年。")
    if not isinstance(data["rows"], list) or not 2 <= len(data["rows"]) <= 1000:
        raise ValueError("须提交 2 到 1000 条律师偏好。")
    revoked = set(trust["revoked"])
    partitions, assignments, grants = {}, {}, {}
    rows, lineage = [], []
    counts = defaultdict(Counter)
    for item in data["rows"]:
        _fields(
            item,
            base.ROW_FIELDS
            | {"family_id", "authorization_id", "error_kind", "cross_case_training"},
        )
        for name in IDS:
            _identifier(item[name])
            if item[name] in revoked:
                raise ValueError("样本、案件、同源案件组或授权已撤销。")
        if item["cross_case_training"] is not True or item["error_kind"] not in ERRORS:
            raise ValueError("缺少明确的跨案件学习许可或错误分类。")
        family, source, grant, split = (
            item[k] for k in ("family_id", "source_id", "authorization_id", "split")
        )
        if (
            assignments.setdefault(source, family) != family
            or grants.setdefault(grant, source) != source
        ):
            raise ValueError("同一案件的关联组或逐案授权不一致。")
        if split not in ("train", "dev") or partitions.setdefault(family, split) != split:
            raise ValueError("关联案件组必须整体划入训练或开发集。")
        row = {k: item[k] for k in base.ROW_FIELDS}
        rows.append(row)
        counts[split][item["error_kind"]] += 1
        lineage.append({"row_sha256": digest(item), "members": [digest(item[k]) for k in IDS]})
    base.validate_rows({"synthetic": False, "rows": rows}, cases)
    for row, item in zip(rows, data["rows"], strict=True):
        validate_pair(row)
        chosen, rejected = _key(row["chosen"]), _key(row["rejected"])
        if ("材料不足" in (chosen, rejected)) != (item["error_kind"] == "abstention"):
            raise ValueError("拒答偏好须与错误分类一致。")
        if chosen == rejected and item["error_kind"] != "citation":
            raise ValueError("仅修正引文的偏好须标为引文错误。")
    _check_near(rows, cases)
    request = {
        "policy": POLICY,
        "synthetic": data["synthetic"],
        "dataset_sha256": digest(data),
        "eval_sha256": digest(cases),
        "keys_sha256": digest(keys),
        "valid_until": data["valid_until"],
        "train": sum(counts["train"].values()),
        "dev": sum(counts["dev"].values()),
        "sources": len(assignments),
        "families": len(partitions),
        "errors": dict(counts),
        "lineage": lineage,
    }
    return request, rows


def statement(request, role):
    if role not in ROLES:
        raise ValueError("审批角色无效。")
    return digest([POLICY, role, ROLES[role], request]).encode("ascii")


def verify_role(request, trust, role, signature):
    keys = trust_keys(trust)
    if (
        digest(keys) != request["keys_sha256"]
        or not isinstance(signature, str)
        or not re.fullmatch("[0-9a-f]{128}", signature)
    ):
        raise ValueError("复核签名或公钥无效。")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(keys[role])).verify(
            bytes.fromhex(signature), statement(request, role)
        )
    except InvalidSignature:
        raise ValueError("签名未覆盖当前角色、偏好批次或评测版本。") from None


def approve(request, trust, signatures):
    _fields(signatures, set(ROLES))
    if impact(request, trust)["status"] == "quarantine":
        raise ValueError("审批已撤销、到期或公钥发生变化。")
    for role in ROLES:
        verify_role(request, trust, role, signatures[role])
    return {**request, "signatures_sha256": digest(signatures), "trust_sha256": digest(trust)}


def impact(audit, trust):
    """Inventory aid only. A clear scan does not verify an adapter."""
    keys = trust_keys(trust)
    if audit["policy"] != POLICY or not audit["lineage"]:
        raise ValueError("跨案件偏好训练审计记录格式不匹配。")
    revoked = {digest(key) for key in trust["revoked"]}
    affected = [r["row_sha256"] for r in audit["lineage"] if not revoked.isdisjoint(r["members"])]
    expired = datetime.now(UTC) >= _instant(audit["valid_until"])
    changed = digest(keys) != audit["keys_sha256"]
    return {
        "status": "quarantine" if affected or expired or changed else "verify_required",
        "affected_rows": affected,
        "expired": expired,
        "keys_changed": changed,
    }
