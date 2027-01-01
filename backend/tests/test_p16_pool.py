"""P16 uses fictional sources and temporary independent keys only."""

import json
from argparse import Namespace
from copy import deepcopy

import pytest

from app.services import p16_pool as pool
from scripts import p14_feedback as cli
from scripts import p16_holdout, p16_writing, p17_bench, p18_bench
from scripts import p16_pool as tool


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), "utf8")


@pytest.fixture
def batch(tmp_path, monkeypatch):
    args = Namespace(
        batch=tmp_path / "fiction", corpus=tmp_path, p15_corpus=tmp_path, command="demo"
    )

    def old(holdouts):
        assert isinstance(holdouts, cli.Holdouts)
        assert holdouts.p15 == tmp_path
        return [
            {"id": "past", "question": "艺术装置何时送至北境？", "evidence": {"E1": "旧展览试题。"}}
        ]

    monkeypatch.setattr(cli, "frozen_cases", old)
    info = tool.run(args)
    monkeypatch.setenv(pool.PIN, info["panel_sha256"])
    monkeypatch.setenv(cli.gov.PIN, info["trust_sha256"])
    args.command = "audit"
    return args


def test_real_path_audit_and_training_boundary(batch):
    audit, rows, ev = cli.preflight(batch)
    assert audit["holdouts"] == ["P11", "P12", "P13", "P14", "P15", "P16", "P17", "P18"]
    assert audit["synthetic"] and audit["pool"]["counts"] == {"hold": 1, "disputed": 1}
    assert audit["pool"]["accepted"] == len(rows) == 10 and len(ev) == 20
    assert audit["train"] == 8 and audit["dev"] == 2 and audit["sources"] == 10
    raw = pool.read_json(batch.batch / "feedback.json")
    assert {r["id"] for r in rows} == {r["id"] for r in raw["rows"][2:]}
    assert all(set(r) == cli.gov.base.ROW_FIELDS for r in rows)
    assert "材料\n" not in json.dumps(audit, ensure_ascii=False)
    assert all(row["id"] not in json.dumps(audit) for row in raw["rows"])
    batch.command = "summary"
    assert tool.run(batch) == audit["pool"]
    with pytest.raises(FileExistsError):
        tool.demo(batch)


@pytest.mark.parametrize(
    "field,value",
    [
        ("scope", "inference"),
        ("source_id", "0" * 32),
        ("redacted", 1),
        ("redacted", False),
        ("valid_until", "2000-01-01T00:00:00Z"),
        ("proof_sha256", "bogus"),
        ("proof_sha256", "d" * 64),
    ],
)
def test_grant_mismatch(batch, field, value):
    path = batch.batch / "grants.json"
    grants = pool.read_json(path)
    next(iter(grants.values()))[field] = value
    save(path, grants)
    with pytest.raises(ValueError, match="授权|签名"):
        cli.preflight(batch)


@pytest.mark.parametrize(
    "name",
    [
        "release-authority",
        "release-privacy",
        "vote-first",
        "vote-second",
        "legal",
        "privacy",
        "authority",
    ],
)
def test_missing_signature(batch, name):
    (batch.batch / f"{name}.json").unlink()
    with pytest.raises(FileNotFoundError):
        cli.preflight(batch)


@pytest.mark.parametrize("field", ["id", "source_id", "family_id", "authorization_id"])
def test_revocation(batch, monkeypatch, field):
    report = cli.run(batch)
    path = batch.batch / "trust.json"
    trust = pool.read_json(path)
    row = pool.read_json(batch.batch / "feedback.json")["rows"][3]
    trust["revoked"] = [row[field]]
    save(path, trust)
    monkeypatch.setenv(cli.gov.PIN, pool.digest(trust))
    analysis = cli.gov.impact(report, trust)
    assert analysis["status"] == "quarantine" and analysis["affected_rows"] == [pool.digest(row)]
    with pytest.raises(ValueError, match="撤销"):
        cli.preflight(batch)


def test_revoked_reviewer_pin_and_key_reuse(batch, monkeypatch):
    monkeypatch.delenv(pool.PIN)
    with pytest.raises(ValueError, match="摘要"):
        cli.run(batch)
    path = batch.batch / "panel.json"
    panel = pool.read_json(path)
    panel["first"] = pool.read_json(batch.batch / "trust.json")["keys"]["legal"]
    save(path, panel)
    monkeypatch.setenv(pool.PIN, pool.digest(panel))
    with pytest.raises(ValueError, match="不同公钥"):
        cli.run(batch)


@pytest.mark.parametrize("which", ["first", "second", "swap"])
def test_forged_votes(batch, which):
    path = batch.batch / f"vote-{'first' if which == 'swap' else which}.json"
    record = pool.read_json(path)
    if which == "swap":
        record = pool.read_json(batch.batch / "vote-second.json")
    else:
        next(iter(record["choices"].values()))["error_kind"] = "unknown"
    save(path, record)
    with pytest.raises(ValueError, match="签名"):
        cli.run(batch)


def test_work_sheets_hide_labels(batch):
    sheets = []
    batch.command = "sheet"
    for role in pool.LAWYERS:
        batch.role = role
        batch.out = batch.batch / f"{role}.json"
        tool.run(batch)
        sheet = pool.read_json(batch.out)
        sheets.append(sheet)
        assert all(
            list(r) == ["A", "B", "error_kind", "evidence", "prompt", "ref", "vote"]
            for r in sheet["items"]
        )
        assert all(
            not r["vote"] and not r["error_kind"] and not r["evidence"] for r in sheet["items"]
        )
        with pytest.raises(FileExistsError):
            tool.run(batch)
    assert {r["ref"] for r in sheets[0]["items"]}.isdisjoint({r["ref"] for r in sheets[1]["items"]})


@pytest.mark.parametrize(
    "field,bad",
    [
        ("prompt", "改题"),
        ("ref", "0" * 64),
        ("A", "改答案"),
        ("vote", ""),
        ("vote", "both"),
        ("evidence", ["E1"]),
        ("error_kind", "role"),
        ("extra", "x"),
    ],
)
def test_invalid_vote(field, bad):
    sheet = pool.worksheet("x", "first", cli.demo_data()["rows"])
    filled = deepcopy(sheet)
    for row in filled["items"]:
        row["vote"] = "hold"
    pool.ballots(sheet, filled)
    filled["items"][0][field] = bad
    with pytest.raises(ValueError):
        pool.ballots(sheet, filled)


def test_ballot_must_cover_evidence():
    sheet = pool.worksheet("scope", "second", cli.demo_data()["rows"][:1])
    filled = deepcopy(sheet)
    item = filled["items"][0]
    item.update(vote="A", error_kind="fact", evidence=["E9"])
    with pytest.raises(ValueError, match="引证"):
        pool.ballots(sheet, filled)
    filled["items"] = []
    with pytest.raises(ValueError, match="行数"):
        pool.ballots(sheet, filled)


def test_diagnostic_quality_excludes_unverified_numbers_and_trivial_pairs():
    row = {
        "prompt": "材料\n[E1] 约定30万元。\n[E2] 判付20元。\n问题\n判付多少元？",
        "chosen": "判付30万元[E2]。",
        "rejected": "判付20元[E1]。",
    }
    assert pool._quality(row) == "unsupported_number"
    row["chosen"] = "判付20万元[E2]。"
    assert pool._quality(row) == "unsupported_number"
    row["chosen"] = "判付20元[E2]。"
    assert pool._quality(row) is None
    row["rejected"] = "判付 20元[E2]。"
    assert pool._quality(row) == "cosmetic"


@pytest.mark.parametrize("target", [p16_holdout, p16_writing, p17_bench, p18_bench])
def test_holdout_version_bound(batch, monkeypatch, target):
    rows = target.cases()
    rows[0]["evidence"]["E1"] += "虚构替换文字。"
    monkeypatch.setattr(target, "cases", lambda: rows)
    with pytest.raises(ValueError, match="签名"):
        cli.run(batch)


@pytest.mark.parametrize("command", ["train", "verify"])
def test_removing_pool_cannot_enable_legacy_real_training(batch, command, monkeypatch):
    (batch.batch / "panel.json").unlink()
    path = batch.batch / "feedback.json"
    save(path, {**pool.read_json(path), "synthetic": False})
    batch.command = command
    monkeypatch.setattr(cli, "_prepare", lambda *args: ({}, []))
    with pytest.raises(ValueError, match="P16"):
        cli.run(batch)


def test_dropping_pool_invalidates_training_signatures(batch):
    (batch.batch / "panel.json").unlink()
    with pytest.raises(ValueError, match="签名"):
        cli.run(batch)


def test_impact_checks_panel_pin(batch, monkeypatch):
    audit = cli.run(batch)
    batch.report = batch.batch / "report.json"
    save(batch.report, {"audit": audit})
    batch.command = "impact"
    batch.trust = batch.batch / "trust.json"
    assert cli.run(batch)["status"] == "verify_required"
    monkeypatch.setenv(pool.PIN, "0" * 64)
    assert cli.run(batch)["status"] == "quarantine"
    monkeypatch.delenv(pool.PIN)
    assert cli.run(batch)["panel_changed_or_unpinned"]


def test_full_manual_release_and_separate_legal_review(batch, tmp_path, monkeypatch):
    # All data and role assignments are fictional. Exercise the signed non-demo path.
    import re

    from cryptography.hazmat.primitives import serialization

    folder = tmp_path / "manual"
    folder.mkdir()
    roster = {role: tool.Ed25519PrivateKey.generate() for role in (*cli.gov.ROLES, *pool.LAWYERS)}
    keys = {r: k.public_key().public_bytes_raw().hex() for r, k in roster.items()}
    trust = {"purpose": cli.gov.POLICY, "keys": {r: keys[r] for r in cli.gov.ROLES}, "revoked": []}
    panel = {r: keys[r] for r in pool.LAWYERS}
    data = pool.read_json(batch.batch / "feedback.json")
    data["synthetic"] = False
    save(folder / "feedback.json", data)
    save(folder / "panel.json", panel)
    save(folder / "trust.json", trust)
    save(folder / "grants.json", pool.read_json(batch.batch / "grants.json"))
    monkeypatch.setenv(pool.PIN, pool.digest(panel))
    monkeypatch.setenv(cli.gov.PIN, pool.digest(trust))
    monkeypatch.setattr(tool.getpass, "getpass", lambda *a: "temporary")
    for role, key in roster.items():
        (tmp_path / role).write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.BestAvailableEncryption(b"temporary"),
            )
        )
    batch.batch = folder
    batch.command = "inspect"
    batch.confirm_scope = tool.run(batch)["scope"]
    batch.command = "sheet"
    batch.role = "first"
    batch.out = tmp_path / "premature.json"
    with pytest.raises(FileNotFoundError):
        tool.run(batch)
    assert not batch.out.exists()
    for role in pool.CLEARANCE:
        batch.command = "release"
        batch.role = role
        batch.key = tmp_path / role
        assert tool.run(batch)["signed"] == role
    for role in pool.LAWYERS:
        batch.command = "sheet"
        batch.role = role
        batch.out = tmp_path / f"{role}.json"
        tool.run(batch)
        batch.sheet = batch.out
        filled = pool.read_json(batch.sheet)
        for item in filled["items"]:
            row = next(r for r in data["rows"] if r["prompt"] == item["prompt"])
            label = "A" if item["A"] == row["chosen"] else "B"
            item.update(
                vote=label,
                evidence=re.findall(r"\[(E\d+)\]", row["chosen"]),
                error_kind=row["error_kind"],
            )
        batch.filled = tmp_path / f"{role}-votes.json"
        save(batch.filled, filled)
        batch.command = "vote"
        batch.out = folder / f"vote-{role}.json"
        batch.key = tmp_path / role
        assert tool.run(batch)["signed"] == role
    batch.command = "inspect"
    batch.confirm_request = cli.run(batch)["request_sha256"]
    for role in cli.gov.ROLES:
        batch.command = "sign"
        batch.role = role
        batch.key = tmp_path / role
        assert cli.run(batch)["signed"] == role
    batch.command = "train"
    audit, rows, _ = cli.preflight(batch)
    assert not audit["synthetic"] and audit["pool"]["accepted"] == len(rows) == 12
    assert audit["holdouts"][-1] == "P18"


def test_p17_policy_is_signed_and_empty_holdout_refused(batch, monkeypatch):
    from app.services import p17_quality

    audit = cli.run(batch)
    assert audit["quality"]["policy"] == p17_quality.POLICY
    assert {r["row_sha256"] for r in audit["quality"]["hard_candidates"]} <= {
        r["row_sha256"] for r in audit["lineage"]
    }
    monkeypatch.setattr(p17_quality, "POLICY", "different")
    with pytest.raises(ValueError, match="签名"):
        cli.run(batch)
    monkeypatch.setattr(p17_bench, "cases", list)
    with pytest.raises(ValueError, match="P17"):
        cli.run(batch)


@pytest.mark.parametrize("target", [p17_bench, p18_bench])
def test_evidence_overlap_refused_before_pool_vote(batch, monkeypatch, target):
    data = pool.read_json(batch.batch / "feedback.json")
    cases = target.cases()
    cases[0]["evidence"]["E1"] = data["rows"][2]["prompt"].splitlines()[1].split(" ", 1)[1]
    monkeypatch.setattr(target, "cases", lambda: cases)
    with pytest.raises(ValueError, match="重合|近重复"):
        cli.preflight(batch)
