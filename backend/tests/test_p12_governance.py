"""P12 preflight tests use invented rows, no model or client data."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.services import p12_governance as gov

CASES = [
    {
        "id": "HOLD1",
        "question": "约定的质保期限是多久？",
        "evidence": {"E1": "设备验收入库后六个月内发生质量故障的，出售方应当承担维修义务。"},
        "answer": "质保期自入库起算六个月[E1]。",
    },
]


def _date(days):
    return (datetime.now(UTC) + timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.fixture
def data():
    return {
        "synthetic": False,
        "rows": [
            {
                "id": "a" * 32,
                "source_id": "b" * 32,
                "split": "train",
                "prompt": "材料\n[E1] 货物周四交给库管。\n问题\n交付发生在何时？",
                "chosen": "周四交付[E1]。",
                "rejected": "周四交付[E2]。",
            },
            {
                "id": "c" * 32,
                "source_id": "d" * 32,
                "split": "dev",
                "prompt": "材料\n[E1] 送检单仅注明型号。\n问题\n检验费是多少？",
                "chosen": "材料不足",
                "rejected": "检验费五百元[E1]。",
            },
        ],
    }


@pytest.fixture
def registry(data, monkeypatch):
    value = {
        "purpose": gov.POLICY,
        "dataset_sha256": gov.digest(data),
        "eval_sha256": gov.digest(CASES),
        "grants": {
            row["id"]: {
                "source_id": row["source_id"],
                "row_sha256": gov.digest(row),
                "authorized": True,
                "redaction_reviewed": True,
                "revoked": False,
                "authorization_id": "e" * 32,
                "privacy_reviewer": "f" * 32,
                "legal_reviewer": "1" * 32,
                "valid_from": _date(-1),
                "valid_until": _date(7),
            }
            for row in data["rows"]
        },
    }
    monkeypatch.setenv(gov.PIN, gov.digest(value))
    return value


def test_audit_reproducible_and_redacted(data, registry):
    report = gov.validate_dataset(data, registry, CASES)
    assert report == gov.validate_dataset(data, registry, CASES)
    assert report["sources"] == 2 and report["train"] == report["dev"] == 1
    assert report["eval_sha256"] == gov.digest(CASES)
    assert report["dataset_sha256"] == gov.digest(data)
    assert report["registry_sha256"] == gov.digest(registry)
    grant = registry["grants"]["a" * 32]
    assert report["valid_until"] == grant["valid_until"]
    assert report["lineage"][0]["grant_sha256"] == gov.digest(grant)
    assert report["lineage"][0]["source_sha256"] == gov.digest("b" * 32)
    wire = json.dumps(report, ensure_ascii=False)
    for key in ("id", "source_id", *gov.TEXT_FIELDS):
        assert data["rows"][0][key] not in wire
    assert grant["privacy_reviewer"] not in wire


def test_pin_mandatory_and_old_approval_fails_after_rotation(data, registry, monkeypatch):
    monkeypatch.delenv(gov.PIN)
    with pytest.raises(ValueError, match="摘要"):
        gov.validate_dataset(data, registry, CASES)
    monkeypatch.setenv(gov.PIN, "0" * 64)
    with pytest.raises(ValueError, match="摘要"):
        gov.validate_dataset(data, registry, CASES)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("authorized", 1),
        ("redaction_reviewed", False),
        ("revoked", True),
        ("revoked", 0),
        ("source_id", "d" * 32),
        ("privacy_reviewer", "1" * 32),
        ("legal_reviewer", "张三"),
        ("row_sha256", "1" * 64),
        pytest.param("valid_from", _date(1), id="future"),
        pytest.param("valid_until", _date(-1), id="expired"),
        pytest.param("valid_until", _date(366), id="too-long"),
        ("valid_until", "2070-01-01"),
        ("valid_until", "2026-02-31T00:00:00Z"),
        ("free_note", "不应包含备注"),
    ],
)
def test_even_pinned_registry_requires_active_approval(data, registry, monkeypatch, field, value):
    registry["grants"]["a" * 32][field] = value
    monkeypatch.setenv(gov.PIN, gov.digest(registry))
    with pytest.raises(ValueError):
        gov.validate_dataset(data, registry, CASES)


def test_training_scope_is_exact_batch(data, registry, monkeypatch):
    registry["purpose"] = "case-local"
    monkeypatch.setenv(gov.PIN, gov.digest(registry))
    with pytest.raises(ValueError, match="专用授权"):
        gov.validate_dataset(data, registry, CASES)
    registry["purpose"] = gov.POLICY
    registry["grants"].pop("a" * 32)
    monkeypatch.setenv(gov.PIN, gov.digest(registry))
    with pytest.raises(ValueError, match="逐条"):
        gov.validate_dataset(data, registry, CASES)


@pytest.mark.parametrize("field", ["prompt", "chosen", "rejected", "split", "source_id"])
def test_authorization_binds_exact_row(data, registry, field):
    if field == "split":
        for row in data["rows"]:
            row[field] = "train" if row[field] == "dev" else "dev"
    elif field == "source_id":
        data["rows"][0][field] = "7" * 32
    else:
        data["rows"][0][field] += "。"
    with pytest.raises(ValueError, match="批准记录"):
        gov.validate_dataset(data, registry, CASES)


def test_demo_has_no_real_registry(data, registry):
    data["synthetic"] = True
    with pytest.raises(ValueError, match="混用"):
        gov.validate_dataset(data, registry, CASES)
    package = gov.read_json(Path(__file__).parents[1] / "scripts/p12_demo.json")
    report = gov.validate_dataset(package, {}, CASES)
    assert report["synthetic"] and report["valid_until"] is None
    assert all(not member["grant_sha256"] for member in report["lineage"])


@pytest.mark.parametrize(
    "bad",
    [
        "甲方张三，",
        "１３８ ００００ ００００",
        "demo@invalid.test",
        "（2026）京01民终123号",
        "a\u200bb",
    ],
)
def test_every_split_even_demo_checked(data, bad):
    data["synthetic"] = True
    data["rows"][1]["rejected"] = bad
    with pytest.raises(ValueError) as error:
        gov.validate_dataset(data, {}, CASES)
    assert bad not in str(error.value)


@pytest.mark.parametrize(
    "bad",
    [
        "问题：约定的质保 期限 是多久!",
        "质保期自入库起算六个月[E7]。",
        "验收入库后六个月内发生质量故障的出售方应当承担维修义务",
    ],
)
def test_no_held_out_content_in_either_answer_or_prompt(data, bad):
    data["synthetic"] = True
    for field in gov.TEXT_FIELDS:
        original = data["rows"][0][field]
        data["rows"][0][field] = bad
        with pytest.raises(ValueError, match="评测"):
            gov.validate_dataset(data, {}, CASES)
        data["rows"][0][field] = original


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("source_id", "b" * 32),
        ("id", "a" * 32),
        ("id", "HOLD1"),
        ("id", 42),
        ("chosen", "周四交付[E9]。"),
        ("rejected", "材料不足。"),
        ("note", "附加字段"),
        ("split", "test"),
        ("split", "train"),
        ("prompt", "材料[E3]货物周四交给库管!问题交付发生在何时"),
    ],
)
def test_schema_and_partition_boundaries(data, key, value):
    data["synthetic"] = True
    data["rows"][1][key] = value
    with pytest.raises(ValueError):
        gov.validate_dataset(data, {}, CASES)


def test_duplicate_keys_and_size_limit(tmp_path, monkeypatch):
    path = tmp_path / "registry.json"
    path.write_text('{"revoked":true,"revoked":false}')
    with pytest.raises(ValueError, match="重复"):
        gov.read_json(path)
    monkeypatch.setattr(gov, "MAX_BYTES", 10)
    with pytest.raises(ValueError, match="超过"):
        gov.read_json(path)


def test_authorization_binds_order_and_holdout(data, registry):
    with pytest.raises(ValueError, match="版本"):
        gov.validate_dataset(data, registry, [dict(CASES[0], id="new")])
    data["rows"].reverse()
    with pytest.raises(ValueError, match="批次"):
        gov.validate_dataset(data, registry, CASES)


def test_cross_split_rewrapped_evidence(data):
    data["synthetic"] = True
    first, second = data["rows"]
    first["prompt"] = "[E1]户外海报设计方案已交付。何时交付？"
    second["prompt"] = "[E2]户外海报设计方案已交付！是否付款？"
    with pytest.raises(ValueError, match="共享"):
        gov.validate_dataset(data, {}, CASES)


def test_external_authorization_rechecked_from_disk(data, registry, monkeypatch, tmp_path):
    from argparse import Namespace

    from scripts.p12 import all_cases, audit

    registry["eval_sha256"] = gov.digest(all_cases())
    args = Namespace(data=tmp_path / "data.json", registry=tmp_path / "registry.json", demo=False)
    args.data.write_text(json.dumps(data), encoding="utf-8")
    args.registry.write_text(json.dumps(registry), encoding="utf-8")
    monkeypatch.setenv(gov.PIN, gov.digest(registry))
    report, _, _ = audit(args)
    assert not report["synthetic"] and report["sources"] == 2
    registry["grants"]["a" * 32]["revoked"] = True
    args.registry.write_text(json.dumps(registry), encoding="utf-8")
    with pytest.raises(ValueError, match="摘要"):
        audit(args)
    monkeypatch.setenv(gov.PIN, gov.digest(registry))
    with pytest.raises(ValueError, match="撤销"):
        audit(args)
