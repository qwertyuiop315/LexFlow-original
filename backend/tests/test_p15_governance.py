"""All long documents, tasks and reviewers below are fictional."""

import json
from argparse import Namespace

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import p14_bench, p15_bench
from scripts import p14_feedback as cli


@pytest.fixture
def pack(tmp_path, monkeypatch):
    args = Namespace(
        command="audit",
        batch=tmp_path / "batch",
        corpus=tmp_path / "old",
        p15_corpus=tmp_path / "new",
    )
    state = {
        "legacy": {"d1": "旧版关税档案记载备品送交日期为二月初。"},
        "new": {"d1": "橙色专柜库房于2024年3月9日逐一查验手工刻制图章并登记至清点记录册。"},
        "retrieved": "专柜库房经查验登记。",
        "manifest": {
            "sources": [{"doc": "d1", "edition": "first"}],
            "tasks": [
                {
                    "id": "test-15",
                    "question": "橙色专柜何时核验手工刻制图章？",
                    "aliases": ["清点时确认"],
                }
            ],
        },
    }
    monkeypatch.setattr(
        p14_bench,
        "manifest",
        lambda: {
            "sources": [{"doc": "d1"}],
            "tasks": [{"id": "test-14", "question": "关税备品何时送达？"}],
        },
    )
    monkeypatch.setattr(p14_bench, "corpus", lambda folder: state["legacy"])
    monkeypatch.setattr(p15_bench, "manifest", lambda: state["manifest"])

    def corpus(folder):
        assert folder == tmp_path / "new"
        return state["new"]

    monkeypatch.setattr(p15_bench, "corpus", corpus)
    monkeypatch.setattr(
        p15_bench,
        "load_cases",
        lambda docs: [
            {**t, "evidence": {"E1": state["retrieved"]}} for t in state["manifest"]["tasks"]
        ],
    )
    args.batch.mkdir()
    keys = {role: Ed25519PrivateKey.generate() for role in cli.gov.ROLES}
    trust = {
        "purpose": cli.gov.POLICY,
        "keys": {role: key.public_key().public_bytes_raw().hex() for role, key in keys.items()},
        "revoked": [],
    }
    monkeypatch.setenv(cli.gov.PIN, cli.digest(trust))
    cli.write_new(args.batch / "trust.json", trust)
    cli.write_new(args.batch / "feedback.json", {**cli.demo_data(), "synthetic": False})
    return args, state, keys


def approve(args, keys):
    request, _, trust = cli.review(args.batch, args.corpus, args.p15_corpus)
    for role, key in keys.items():
        cli.sign(args.batch, role, key, request, trust)
    return request


def test_both_generations_bound_no_training_leak(pack):
    args, state, keys = pack
    request = approve(args, keys)
    audit, rows, replay = cli.preflight(args)
    assert not args.demo and len(rows) == 12 and len(replay) == 20
    assert request["holdouts"] == ["P11", "P12", "P13", "P14", "P15"]
    assert audit["eval_sha256"] == cli.digest(
        cli.frozen_cases(cli.Holdouts(args.corpus, args.p15_corpus))
    )
    result = json.dumps([audit, rows, replay], ensure_ascii=False)
    assert all(
        v not in result
        for v in (
            state["legacy"]["d1"],
            state["new"]["d1"],
            state["retrieved"],
            state["manifest"]["tasks"][0]["question"],
        )
    )


@pytest.mark.parametrize("command", ["inspect", "sign", "audit", "train", "verify"])
def test_real_requires_p15_before_model_or_key_access(pack, command):
    args, _, _ = pack
    args.command = command
    args.p15_corpus = None
    with pytest.raises(ValueError, match="--p15-corpus"):
        cli.run(args)


@pytest.mark.parametrize("change", ["legacy", "new", "retrieved", "gold", "source", "question"])
def test_signature_covers_both_generations(pack, change):
    args, state, keys = pack
    approve(args, keys)
    if change in ("legacy", "new"):
        state[change]["d1"] += "另有补充附件。"
    elif change == "retrieved":
        state["retrieved"] += "核实无误。"
    elif change == "gold":
        state["manifest"]["tasks"][0]["aliases"].append("再次查验")
    elif change == "source":
        state["manifest"]["sources"][0]["edition"] = "second"
    else:
        state["manifest"]["tasks"][0]["question"] = "哪位经手人清点过工具？"
    with pytest.raises(ValueError, match="签名"):
        cli.run(args)


@pytest.mark.parametrize("change", ["question", "full", "normalized"])
def test_p15_overlap_blocks_before_signing(pack, change):
    args, state, _ = pack
    path = args.batch / "feedback.json"
    data = cli.read_json(path)
    text = state["manifest"]["tasks"][0]["question"] if change == "question" else state["new"]["d1"]
    if change == "normalized":
        text = text.replace("2024年3月9日", "2026年4月1日")
    data["rows"][0]["rejected"] = text
    path.write_text(json.dumps(data), encoding="utf8")
    with pytest.raises(ValueError, match="评测|近重复") as error:
        cli.review(args.batch, args.corpus, args.p15_corpus)
    assert text not in str(error.value)


def test_legacy_demo_signatures_do_not_cross_versions(pack, monkeypatch):
    args, _, _ = pack
    args.batch = args.batch.parent / "demo"
    info = cli.demo(args.batch, args.corpus)
    monkeypatch.setenv(cli.gov.PIN, info["trust_sha256"])
    with pytest.raises(ValueError, match="签名"):
        cli.run(args)
    args.p15_corpus = None
    assert "holdouts" not in cli.run(args)


def test_extended_demo_cannot_drop_holdout(pack, monkeypatch):
    args, _, _ = pack
    args.batch = args.batch.parent / "demo"
    info = cli.demo(args.batch, args.corpus, args.p15_corpus)
    monkeypatch.setenv(cli.gov.PIN, info["trust_sha256"])
    assert cli.run(args)["holdouts"][-1] == "P15"
    args.p15_corpus = None
    with pytest.raises(ValueError, match="签名"):
        cli.run(args)


def test_missing_source_stops_review(pack):
    args, state, _ = pack
    state["new"].clear()
    with pytest.raises(ValueError, match="P15"):
        cli.run(args)
