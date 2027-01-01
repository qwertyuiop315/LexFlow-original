"""Signed independent preference reviews. No application or model access."""

import hmac
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import p14_governance as gov
from .p12_governance import _fields, _instant, _key, digest, read_json

POLICY = "lexflow-p16-independent-review-v1"
PIN = "LEXFLOW_P16_PANEL_SHA256"
LAWYERS = ("first", "second")
CLEARANCE = ("authority", "privacy")


def _sha(s):
    return isinstance(s, str) and re.fullmatch("[0-9a-f]{64}", s) is not None


def _grant_check(data, grants):
    owners = {r["authorization_id"]: r["source_id"] for r in data["rows"]}
    _fields(grants, set(owners))
    now = datetime.now(UTC)
    for grant_id, source in owners.items():
        item = grants[grant_id]
        _fields(
            item, {"source_id", "valid_from", "valid_until", "scope", "redacted", "proof_sha256"}
        )
        start, end = _instant(item["valid_from"]), _instant(item["valid_until"])
        if (
            item["source_id"] != source
            or item["scope"] != POLICY
            or item["redacted"] is not True
            or not _sha(item["proof_sha256"])
            or not start <= now < end
            or end - start > timedelta(days=365)
            or start > _instant(data["valid_from"])
            or end < _instant(data["valid_until"])
        ):
            raise ValueError("逐案授权来源、用途、脱敏、留档凭证或期限未通过。")


def context(folder, data, trust, request):
    keys = gov.trust_keys(trust)
    panel = read_json(folder / "panel.json")
    _fields(panel, set(LAWYERS))
    if not all(_sha(k) for k in panel.values()) or len({*keys.values(), *panel.values()}) != 5:
        raise ValueError("两名独立律师与三名批次审批人须使用不同公钥。")
    pin = os.getenv(PIN, "")
    if not _sha(pin) or not hmac.compare_digest(pin, digest(panel)):
        raise ValueError("律师公钥清单与管理员固定摘要不一致。")
    grants = read_json(folder / "grants.json")
    _grant_check(data, grants)
    if request["dataset_sha256"] != digest(data) or request["keys_sha256"] != digest(keys):
        raise ValueError("批次与审核请求不一致。")
    scope = digest([POLICY, request, trust, panel, grants])
    return scope, {**keys, **panel}


def statement(scope, role, submission):
    return digest([POLICY, scope, role, submission]).encode("ascii")


def validate_signature(scope, role, submission, signature, keys):
    if not isinstance(signature, str) or not re.fullmatch("[a-f0-9]{128}", signature):
        raise ValueError("复核签名格式错误。")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(keys[role])).verify(
            bytes.fromhex(signature), statement(scope, role, submission)
        )
    except InvalidSignature:
        raise ValueError("签名不覆盖当前复核内容、授权、角色或评测集。") from None


def clearance(folder, scope, keys):
    for role in CLEARANCE:
        validate_signature(scope, role, "release", read_json(folder / f"release-{role}.json"), keys)


def _slot(scope, role, row):
    ref = digest([scope, role, row["id"]])
    return ref, "AB"[int(ref[-1], 16) % 2]


def worksheet(scope, role, rows):
    if role not in LAWYERS:
        raise ValueError("未知律师审阅角色。")
    items = []
    for row in rows:
        ref, preferred = _slot(scope, role, row)
        # Reference and option order have separate domains. Do not leak the preferred
        # option through the public reference or the order of rows.
        items.append(
            {
                "ref": digest(["worksheet", ref]),
                "prompt": row["prompt"],
                preferred: row["chosen"],
                "B" if preferred == "A" else "A": row["rejected"],
                "vote": "",
                "error_kind": "",
                "evidence": [],
            }
        )
    # Canonical key order is important: the first option inserted above is preferred.
    return {
        "scope": scope,
        "role": role,
        "items": [dict(sorted(item.items())) for item in sorted(items, key=lambda i: i["ref"])],
    }


def ballots(expected, completed):
    _fields(completed, set(expected))
    if (
        completed["role"] != expected["role"]
        or completed["scope"] != expected["scope"]
        or not isinstance(completed["items"], list)
        or len(completed["items"]) != len(expected["items"])
    ):
        raise ValueError("问卷版本、角色或行数错误。")
    choices = {}
    for src, item in zip(expected["items"], completed["items"], strict=True):
        _fields(item, set(src))
        if any(src[k] != item[k] for k in ("ref", "prompt", "A", "B")):
            raise ValueError("问卷题面、排序或候选项已变更。")
        vote = item["vote"]
        kind = item["error_kind"]
        labels = item["evidence"]
        if vote not in ("A", "B", "hold") or not isinstance(labels, list):
            raise ValueError("请逐条给出偏好或明确暂缓。")
        if vote == "hold":
            if kind != "" or labels:
                raise ValueError("暂缓条目不能携带偏好。")
        else:
            if kind not in gov.ERRORS or labels != re.findall(r"\[(E[1-9][0-9]*)\]", item[vote]):
                raise ValueError("请独立核对错误类型和原文引证编号。")
        choices[item["ref"]] = {"vote": vote, "error_kind": kind, "evidence": labels}
    return choices


def _quality(row):
    chosen = row["chosen"]
    rejected = row["rejected"]
    if _key(chosen) == _key(rejected) and set(re.findall(r"\[E\d+\]", chosen)) == set(
        re.findall(r"\[E\d+\]", rejected)
    ):
        return "cosmetic"
    # Only support explicit numeric evidence. Derived quantities require a separate
    # checked calculation workflow and are kept out of this version of the pool.
    evidence = {
        line.split(" ", 1)[0]: line.split(" ", 1)[1] for line in row["prompt"].splitlines()[1:-2]
    }
    refs = re.findall(r"\[E\d+\]", chosen)

    def numbers(s):
        return Counter(re.findall(r"[-+]?\d+(?:\.\d+)?(?:亿元|万元|元|年|个月|月|日|天|%|％)?", s))

    if numbers(re.sub(r"\[E\d+\]", "", chosen)) - numbers(" ".join(evidence[k] for k in refs)):
        return "unsupported_number"
    return None


def selection(folder, data, scope, keys):
    clearance(folder, scope, keys)
    votes = {}
    signatures = {}
    for role in LAWYERS:
        record = read_json(folder / f"vote-{role}.json")
        _fields(record, {"choices", "signature"})
        choices = record["choices"]
        validate_signature(
            scope,
            role,
            [digest(worksheet(scope, role, data["rows"])), choices],
            record["signature"],
            keys,
        )
        sheet = worksheet(scope, role, data["rows"])
        _fields(choices, {item["ref"] for item in sheet["items"]})
        for item in sheet["items"]:
            choice = choices[item["ref"]]
            _fields(choice, {"vote", "error_kind", "evidence"})
            item.update(choice)
        votes[role] = ballots(worksheet(scope, role, data["rows"]), sheet)
        signatures[role] = record["signature"]
    accepted = []
    counts = Counter()
    deferred = []
    for row in data["rows"]:
        decisions = []
        for role in LAWYERS:
            ref, preferred = _slot(scope, role, row)
            choice = votes[role][digest(["worksheet", ref])]
            code = (
                "hold"
                if choice["vote"] == "hold"
                else "approve"
                if choice["vote"] == preferred
                else "reverse"
            )
            decisions.append((code, choice["error_kind"]))
        if any(d[0] == "hold" for d in decisions):
            reason = "hold"
        elif decisions[0] != decisions[1]:
            reason = "disputed"
        elif decisions[0] != ("approve", row["error_kind"]):
            reason = "author_mismatch"
        else:
            reason = _quality(row)
        if reason:
            deferred.append({"row_sha256": digest(row), "reason": reason})
            counts[reason] += 1
        else:
            accepted.append(row)
    return {**data, "rows": accepted}, {
        "policy": POLICY,
        "scope": scope,
        "panel_sha256": digest({role: keys[role] for role in LAWYERS}),
        "votes_sha256": digest(signatures),
        "submitted": len(data["rows"]),
        "accepted": len(accepted),
        "deferred": deferred,
        "counts": dict(counts),
    }
