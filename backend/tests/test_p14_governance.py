"""All preferences use fictional material and short-lived test keys."""

import json
from argparse import Namespace
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.services import p14_governance as gov
from scripts import p14_feedback as cli

CASES = [
    {
        "id": "held-14",
        "question": "何时确认收到储运设备？",
        "evidence": {"E1": "交接员于2024年3月28日核对专用设备保管与整备费用后出具结算凭证。"},
    }
]


@pytest.fixture
def batch(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "frozen_cases", lambda _: CASES)
    folder = tmp_path / "batch"
    pin = cli.demo(folder, tmp_path)["trust_sha256"]
    monkeypatch.setenv(gov.PIN, pin)
    args = Namespace(batch=folder, corpus=tmp_path, command="audit")
    return args, cli.read_json(folder / "feedback.json"), cli.read_json(folder / "trust.json")


def replace(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def test_demo_issues_only_signatures_and_public_keys(batch):
    args, data, trust = batch
    assert {p.name for p in args.batch.iterdir()} == {
        "authority.json",
        "legal.json",
        "privacy.json",
        "trust.json",
        "feedback.json",
    }
    record, rows, eval_cases = cli.preflight(args)
    assert args.demo and record["synthetic"] and record == cli.run(args)
    assert record["train"] == 10 and record["dev"] == 2 and record["families"] == 12
    assert len(eval_cases) == 20 and len(rows) == 12 and "authorization_id" not in rows[0]
    report = json.dumps(record, ensure_ascii=False)
    for key in (*gov.IDS, "prompt", "chosen", "rejected"):
        assert data["rows"][0][key] not in report
    assert gov.impact(record, trust)["status"] == "verify_required"
    with pytest.raises(FileExistsError):
        cli.demo(args.batch, args.corpus)


@pytest.mark.parametrize("key", gov.IDS)
def test_revocation_finds_affected_artifact_and_stops_replay(batch, key, monkeypatch):
    args, data, trust = batch
    original = cli.run(args)
    row = data["rows"][0]
    trust["revoked"] = [row[key]]
    replace(args.batch / "trust.json", trust)
    with pytest.raises(ValueError, match="管理员"):
        cli.run(args)
    monkeypatch.setenv(gov.PIN, gov.digest(trust))
    with pytest.raises(ValueError, match="撤销"):
        cli.run(args)
    result = gov.impact(original, trust)
    assert result["status"] == "quarantine" and result["affected_rows"] == [gov.digest(row)]


@pytest.mark.parametrize("role", gov.ROLES)
def test_roles_cannot_substitute(batch, role):
    args, _, _ = batch
    another = next(k for k in gov.ROLES if k != role)
    replace(args.batch / f"{role}.json", cli.read_json(args.batch / f"{another}.json"))
    with pytest.raises(ValueError, match="签名"):
        cli.run(args)


def test_duplicate_reviewer_key_and_missing_pin(batch, monkeypatch):
    args, _, trust = batch
    monkeypatch.delenv(gov.PIN)
    with pytest.raises(ValueError, match="管理员"):
        cli.run(args)
    trust["keys"]["privacy"] = trust["keys"]["legal"]
    monkeypatch.setenv(gov.PIN, gov.digest(trust))
    replace(args.batch / "trust.json", trust)
    with pytest.raises(ValueError, match="独立"):
        cli.run(args)


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("cross_case_training", False, "许可"),
        ("cross_case_training", 1, "许可"),
        ("error_kind", "fact2", "分类"),
        ("error_kind", "role", "签名"),
        ("feedback_id", "p13-direct", "字段"),
        ("chosen", "另有约定[E9]。", "编号"),
        ("chosen", "当日签收[E1]。", "签名"),
        ("rejected", "１３８ ００００ ００００", "脱敏"),
        ("rejected", "何时确认收到储运设备？", "评测"),
        ("rejected", "交接员于2026年6月18日核对专用设备保管与整备费用后出具结算凭证。", "近重复"),
    ],
)
def test_no_implicit_consent_or_tampering_or_contamination(batch, field, value, reason):
    args, data, _ = batch
    data["rows"][0][field] = value
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match=reason) as error:
        cli.run(args)
    assert str(value) not in str(error.value)


@pytest.mark.parametrize("field", ["source_id", "family_id", "authorization_id"])
def test_matter_family_and_authorization_split(batch, field):
    args, data, _ = batch
    data["rows"][-1][field] = data["rows"][0][field]
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match="关联"):
        cli.run(args)


def test_expiry_and_eval_drift(batch, monkeypatch):
    args, data, _ = batch
    monkeypatch.setattr(cli, "frozen_cases", lambda _: [dict(CASES[0], id="another")])
    with pytest.raises(ValueError, match="签名"):
        cli.run(args)
    data["valid_until"] = (datetime.now(UTC) - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match="到期"):
        cli.run(args)


def test_real_path_requires_confirmed_digest_and_encrypted_private_keys(batch, monkeypatch):
    args, data, trust = batch
    args.batch = args.corpus / "separate"
    args.batch.mkdir()
    keys = {role: Ed25519PrivateKey.generate() for role in gov.ROLES}
    trust["keys"] = {k: v.public_key().public_bytes_raw().hex() for k, v in keys.items()}
    monkeypatch.setenv(gov.PIN, gov.digest(trust))
    cli.write_new(args.batch / "trust.json", trust)
    cli.write_new(args.batch / "feedback.json", {**data, "synthetic": False})
    args.command = "inspect"
    request = cli.run(args)["request_sha256"]
    args.command = "sign"
    args.confirm_request = "stale"
    with pytest.raises(ValueError, match="复核"):
        cli.run(args)
    args.confirm_request = request
    monkeypatch.setattr(cli.getpass, "getpass", lambda _: "testing")
    for role, key in keys.items():
        args.key = args.corpus / f"{role}.pem"
        args.key.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(b"testing"),
            )
        )
        args.role = role
        assert cli.run(args)["signed"] == role
    args.command = "audit"
    assert not cli.run(args)["synthetic"] and not args.demo


def test_private_preference_kind_consistency(batch):
    args, data, _ = batch
    data["rows"][2]["error_kind"] = "fact"
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match="拒答"):
        cli.run(args)
    data["rows"][2]["error_kind"] = "abstention"
    data["rows"][3]["error_kind"] = "role"
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match="引文"):
        cli.run(args)


def test_renumbered_reordered_duplicate_is_flagged(batch):
    args, data, _ = batch
    row = data["rows"][0]
    lines = row["prompt"].splitlines()
    data["rows"][1]["prompt"] = "\n".join([lines[0], lines[2], lines[1], *lines[3:]])
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match="偏好方向"):
        cli.run(args)


def test_cross_split_reworded_fragment_is_flagged(batch):
    args, data, _ = batch
    for row, x in zip((data["rows"][0], data["rows"][-1]), (82, 25), strict=True):
        row["rejected"] = f"现场工作人员只收到全套包装清单{x}册并交由储运站保管[E1]。"
    replace(args.batch / "feedback.json", data)
    with pytest.raises(ValueError, match="开发集存在连续"):
        cli.run(args)


def test_training_blocks_write_on_final_recheck(tmp_path):
    torch = pytest.importorskip("torch")
    hf = pytest.importorskip("transformers")
    pytest.importorskip("safetensors")
    from test_p12_train import Tokenizer

    config = hf.Qwen2Config(
        vocab_size=128,
        hidden_size=32,
        intermediate_size=64,
        num_hidden_layers=2,
        num_attention_heads=4,
        num_key_value_heads=2,
        max_position_embeddings=256,
    )
    model = hf.Qwen2ForCausalLM(config).eval()
    rows = cli.p12.demo_data()["rows"]
    checks = []

    def recheck():
        checks.append(True)
        if len(checks) == 3:
            raise ValueError("撤销")

    with torch.random.fork_rng(devices=[]), pytest.raises(ValueError, match="撤销"):
        cli.p12_train.train(
            model, Tokenizer(), [rows[0], rows[-1]], tmp_path / "adapter", 1, 1, recheck=recheck
        )
    assert len(checks) == 3 and not (tmp_path / "adapter").exists()


def test_holdout_includes_full_decisions_outside_answer_spans(tmp_path, monkeypatch):
    from scripts import p14_bench

    text = "仓库核查记录中明确载明送检纸质原件共八件均已封存并称重。"
    monkeypatch.setattr(p14_bench, "corpus", lambda folder: {"d1": text})
    monkeypatch.setattr(
        p14_bench,
        "manifest",
        lambda: {
            "tasks": [{"id": "holdout14", "question": "检验费是否已付？"}],
            "sources": [{"doc": "d1"}],
        },
    )
    cases = cli.frozen_cases(tmp_path)
    assert len(cases) == 14 + 20 + 104 + 2
    assert cases[-1]["evidence"]["E1"] == text
    rows = cli.p12.demo_data()["rows"]
    rows[-1]["rejected"] = text
    with pytest.raises(ValueError, match="评测"):
        gov.base.validate_rows({"synthetic": True, "rows": rows}, cases)
