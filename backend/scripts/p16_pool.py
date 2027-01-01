"""Offline P16 preference review. Only demo uses generated private keys."""

import argparse
import getpass
import json
import os
import re
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import p14_governance as gov
from app.services import p16_pool as pool
from app.services.p12_governance import digest, read_json
from scripts import p14_feedback as cli


def _private(path):
    key = load_pem_private_key(path.read_bytes(), password=getpass.getpass("私钥口令 ").encode())
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("需要独立的 Ed25519 密钥。")
    return key


def vote(sheet, completed, key):
    choices = pool.ballots(sheet, completed)
    signature = key.sign(
        pool.statement(sheet["scope"], sheet["role"], [digest(sheet), choices])
    ).hex()
    return {"signature": signature, "choices": choices}


def demo(args, *, p19=False):
    folder = args.batch
    data = cli.demo_data()
    if p19:
        from scripts import p19_data

        # The first two P14 controls receive a disagreement and a hold vote.
        data["rows"] = data["rows"][:2] + p19_data.rows()
    signers = {k: Ed25519PrivateKey.generate() for k in (*gov.ROLES, *pool.LAWYERS)}
    keys = {role: key.public_key().public_bytes_raw().hex() for role, key in signers.items()}
    trust = {"purpose": gov.POLICY, "keys": {r: keys[r] for r in gov.ROLES}, "revoked": []}
    panel = {r: keys[r] for r in pool.LAWYERS}
    grants = {
        row["authorization_id"]: {
            "source_id": row["source_id"],
            "redacted": True,
            "scope": pool.POLICY,
            "valid_from": data["valid_from"],
            "valid_until": data["valid_until"],
            "proof_sha256": digest(["synthetic", row["authorization_id"]]),
        }
        for row in data["rows"]
    }
    previous = {name: os.getenv(name) for name in (gov.PIN, pool.PIN)}
    try:
        os.environ[gov.PIN] = digest(trust)
        os.environ[pool.PIN] = digest(panel)
        folder.mkdir(mode=0o700, exist_ok=False)
        for name, value in [
            ("trust", trust),
            ("panel", panel),
            ("feedback", data),
            ("grants", grants),
        ]:
            cli.write_new(folder / f"{name}.json", value)
        _, _, _, scope, _ = cli.pool_context(folder, args.corpus, args.p15_corpus)
        for role in pool.CLEARANCE:
            cli.write_new(
                folder / f"release-{role}.json",
                signers[role].sign(pool.statement(scope, role, "release")).hex(),
            )
        for role in pool.LAWYERS:
            sheet = pool.worksheet(scope, role, data["rows"])
            filled = pool.worksheet(scope, role, data["rows"])
            for i, row in enumerate(data["rows"]):
                ref, preferred = pool._slot(scope, role, row)
                entry = next(
                    item for item in filled["items"] if item["ref"] == digest(["worksheet", ref])
                )
                if i == 1 and role == "first":
                    entry["vote"] = "hold"
                    continue
                if i == 0 and role == "second":
                    preferred = "B" if preferred == "A" else "A"
                entry.update(
                    vote=preferred,
                    error_kind=row["error_kind"],
                    evidence=re.findall(r"\[(E\d+)\]", entry[preferred]),
                )
            cli.write_new(folder / f"vote-{role}.json", vote(sheet, filled, signers[role]))
        request, _, _ = cli.review(folder, args.corpus, args.p15_corpus)
        for role in gov.ROLES:
            cli.sign(folder, role, signers[role], request, trust)
        return {
            "synthetic": True,
            "trust_sha256": digest(trust),
            "panel_sha256": digest(panel),
            "request_sha256": digest(request),
            "pool": request["pool"],
        }
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def run(args):
    if args.command == "demo":
        return demo(args)
    if args.command == "vote":
        sheet = read_json(args.sheet)
        filled = read_json(args.filled)
        if sheet["scope"] != args.confirm_scope or sheet["role"] not in pool.LAWYERS:
            raise ValueError("请单独核对授权范围与律师代号。")
        pool.ballots(sheet, filled)
        result = vote(sheet, filled, _private(args.key))
        cli.write_new(args.out, result)
        return {"signed": sheet["role"], "submission_sha256": digest(result)}
    data, _, _, scope, keys = cli.pool_context(args.batch, args.corpus, args.p15_corpus)
    if args.command == "inspect":
        return {"scope": scope, "synthetic": data["synthetic"], "submitted": len(data["rows"])}
    if args.command == "release":
        if args.confirm_scope != scope:
            raise ValueError("请重新复核授权和脱敏范围。")
        signature = _private(args.key).sign(pool.statement(scope, args.role, "release")).hex()
        pool.validate_signature(scope, args.role, "release", signature, keys)
        cli.write_new(args.batch / f"release-{args.role}.json", signature)
        return {"signed": args.role, "scope": scope}
    if args.command == "summary":
        return pool.selection(args.batch, data, scope, keys)[1]
    pool.clearance(args.batch, scope, keys)
    sheet = pool.worksheet(scope, args.role, data["rows"])
    cli.write_new(args.out, sheet)
    return {"scope": scope, "worksheet_sha256": digest(sheet), "role": args.role}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("demo", "inspect", "release", "sheet", "vote", "summary"):
        item = sub.add_parser(name)
        for arg in ("sheet", "filled") if name == "vote" else ("batch", "corpus", "p15-corpus"):
            item.add_argument("--" + arg, type=Path, required=True)
        if name in ("release", "vote"):
            item.add_argument("--confirm-scope", required=True)
            item.add_argument("--key", type=Path, required=True)
        if name in ("sheet", "vote"):
            item.add_argument("--out", type=Path, required=True)
        if name in ("release", "sheet"):
            item.add_argument(
                "--role",
                choices=pool.CLEARANCE if name == "release" else pool.LAWYERS,
                required=True,
            )
    try:
        result = run(parser.parse_args())
    except (OSError, ValueError, TypeError, KeyError, EOFError, IndexError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else "请检查批次、文件、密钥或运行环境。")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
