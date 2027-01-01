"""Offline, fail-closed validation for P12 Chinese preference pairs."""

import hmac
import json
import os
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path

from .dpo_data import MAX_BYTES, MAX_PAIRS, _check_text, _identity, _unique
from .outbound_guard import walk_strings

POLICY = "lexflow-p12-offline-preference-v1"
PIN = "LEXFLOW_P12_REGISTRY_SHA256"
TEXT_FIELDS = ("prompt", "chosen", "rejected")
ROW_FIELDS = {"id", "source_id", "split", *TEXT_FIELDS}
GRANT_FIELDS = {
    "source_id",
    "row_sha256",
    "authorized",
    "redaction_reviewed",
    "revoked",
    "authorization_id",
    "privacy_reviewer",
    "legal_reviewer",
    "valid_from",
    "valid_until",
}


def read_json(path: str | Path):
    """Use this at every file boundary, including when rechecking before export."""
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("离线数据文件超过 8 MiB。")
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("离线数据必须是 UTF-8 JSON。") from exc


def digest(value) -> str:
    """Hash parsed JSON canonically. Order of rows, unlike order of keys, matters."""
    raw = json.dumps(
        value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    )
    return sha256(raw.encode("utf-8")).hexdigest()


def _fields(value, expected):
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError("字段缺失或含未获批准的附加信息。")


def _identifier(value, synthetic=False):
    pattern = r"[a-zA-Z0-9_-]{1,64}" if synthetic else r"[a-f0-9]{32}"
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValueError("需要不含身份信息的规范代号。")


def _instant(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
        raise ValueError("授权时间必须采用精确到秒的 UTC 格式。")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("无效授权时间。") from None


def _check_registry(data, registry, cases):
    rows = data["rows"]
    _fields(registry, {"purpose", "grants", "dataset_sha256", "eval_sha256"})
    grants = registry["grants"]
    if (
        registry["purpose"] != POLICY
        or not isinstance(grants, dict)
        or set(grants) != {r["id"] for r in rows}
    ):
        raise ValueError("离线偏好训练专用授权须逐条覆盖本批次。")
    expected = os.getenv(PIN, "")
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or not hmac.compare_digest(
        expected, digest(registry)
    ):
        raise ValueError("当前审批清单与管理员独立固定的摘要不符或摘要缺失。")
    now = datetime.now(UTC)
    expiries = []
    for row in rows:
        grant = grants[row["id"]]
        _fields(grant, GRANT_FIELDS)
        for key in ("authorization_id", "privacy_reviewer", "legal_reviewer"):
            _identifier(grant[key])
        if grant["privacy_reviewer"] == grant["legal_reviewer"]:
            raise ValueError("脱敏及法律偏好须由不同复核人确认。")
        if (
            grant["authorized"] is not True
            or grant["redaction_reviewed"] is not True
            or grant["revoked"] is not False
        ):
            raise ValueError("授权已撤销或尚未完成审批。")
        if grant["source_id"] != row["source_id"] or grant["row_sha256"] != digest(row):
            raise ValueError("样本或来源与批准记录不一致。")
        start, end = _instant(grant["valid_from"]), _instant(grant["valid_until"])
        if not start <= now < end or end - start > timedelta(days=365):
            raise ValueError("授权不在有效期或跨度超过一年。")
        expiries.append(grant["valid_until"])
    if registry["dataset_sha256"] != digest(data) or registry["eval_sha256"] != digest(cases):
        raise ValueError("批准批次或独立评测版本不一致。")
    return min(expiries)


def _key(value):
    # Ignore renumbered evidence labels and redaction aliases in duplicate checks.
    text = re.sub(r"\[\s*e\s*\d+\s*\]", "", _identity(value))
    return "".join(c for c in text if c.isalnum())


def _eval_keys(cases):
    if not isinstance(cases, list) or not cases:
        raise ValueError("缺少独立评测集。")
    ids, keys = set(), set()
    for case in cases:
        if (
            not isinstance(case, dict)
            or not isinstance(case.get("id"), str)
            or not case["id"]
            or case["id"] in ids
        ):
            raise ValueError("评测题号无效或重复。")
        ids.add(case["id"])
        evidence = case.get("evidence")
        if (
            not isinstance(evidence, dict)
            or not evidence
            or any(
                not isinstance(text, str) or not _key(text)
                for text in [case.get("question"), *evidence.values()]
            )
        ):
            raise ValueError("缺少评测问题或证据。")
        keys.update(_key(text) for text in walk_strings(case) if len(text) >= 8)
        keys.update(_key(text) for text in (case["question"], *evidence.values()))
    keys.discard("材料不足")
    return ids, keys - {""}


def _windows(text, size):
    for i in range(len(text) - size + 1):
        yield text[i : i + size]


def _check_overlap(rows, cases):
    ids, held_out = _eval_keys(cases)
    # Index evaluation text only. Long verbatim extracts survive wrapper prompts,
    # while complete, shorter questions survive embedding inside a response too.
    chunks = {part for key in held_out for part in _windows(key, 24)}
    short = [key for key in held_out if 6 <= len(key) < 24]
    prompts, owners = set(), {}
    for row in rows:
        if row["id"] in ids or row["source_id"] in ids:
            raise ValueError("评测代号不得用于学习。")
        prompt, chosen, rejected = [_key(row[field]) for field in TEXT_FIELDS]
        if (
            not all((prompt, chosen, rejected))
            or prompt in prompts
            or _identity(row["chosen"]) == _identity(row["rejected"])
        ):
            raise ValueError("空白、重复问题或偏好答案等价。")
        prompts.add(prompt)
        # A response that only fixes a citation is a valid preference. Across
        # partitions the same wording with altered citations is still leakage.
        fragments = {_key(line) for line in re.split(r"[\r\n。！？；]+", row["prompt"])}
        for text in (prompt, chosen, rejected, *(part for part in fragments if len(part) >= 8)):
            if text == "材料不足":
                continue
            if (
                text in held_out
                or any(key in text for key in short)
                or any(part in chunks for part in _windows(text, 24))
            ):
                raise ValueError("样本与独立评测文本重合。")
            if owners.setdefault(text, row["split"]) != row["split"]:
                raise ValueError("训练和开发集共享问题或答案。")


def validate_rows(data: dict, cases: list[dict]) -> None:
    """Content checks only. Callers must independently verify the authorization."""
    _fields(data, {"synthetic", "rows"})
    synthetic, rows = data["synthetic"], data["rows"]
    if (
        not isinstance(synthetic, bool)
        or not isinstance(rows, list)
        or not 2 <= len(rows) <= MAX_PAIRS
    ):
        raise ValueError("需指定演练标记并提供 2 至 1000 条样本。")
    ids, sources = set(), {}
    for row in rows:
        _fields(row, ROW_FIELDS)
        _identifier(row["id"], synthetic)
        _identifier(row["source_id"], synthetic)
        if row["id"] in ids or row["split"] not in ("train", "dev"):
            raise ValueError("样本代号重复或分组不合法。")
        ids.add(row["id"])
        if sources.setdefault(row["source_id"], row["split"]) != row["split"]:
            raise ValueError("同一来源不得跨训练和开发集。")
        for field in TEXT_FIELDS:
            _check_text(row[field])
    if set(sources.values()) != {"train", "dev"}:
        raise ValueError("必须独立保留训练和开发来源。")
    _check_overlap(rows, cases)


def validate_dataset(data: dict, registry: dict, cases: list[dict]) -> dict:
    """Return digest-only lineage. Never include input strings in diagnostics."""
    validate_rows(data, cases)
    synthetic, rows = data["synthetic"], data["rows"]
    if synthetic and registry != {}:
        raise ValueError("演练样本不可混用真实授权。")
    expiration = None if synthetic else _check_registry(data, registry, cases)
    train = sum(r["split"] == "train" for r in rows)
    return {
        "policy": POLICY,
        "dataset_sha256": digest(data),
        "registry_sha256": digest(registry),
        "eval_sha256": digest(cases),
        "synthetic": synthetic,
        "train": train,
        "dev": len(rows) - train,
        "sources": len({r["source_id"] for r in rows}),
        "valid_until": expiration,
        "lineage": [
            {
                "row_sha256": digest(row),
                "source_sha256": digest(row["source_id"]),
                "grant_sha256": None if synthetic else digest(registry["grants"][row["id"]]),
            }
            for row in rows
        ],
    }
