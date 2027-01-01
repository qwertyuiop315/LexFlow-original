"""Offline lawyer preferences with P11–P18 holdout checks. Never reads the application DB or P13 local feedback."""

import argparse
import getpass
import json
import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import p14_governance as gov
from app.services.p12_governance import digest, read_json
from scripts import p12, p12_train, p13_eval

PANEL_HOLDOUTS = ("P11", "P12", "P13", "P14", "P15", "P16", "P17", "P18")


@dataclass(frozen=True)
class Holdouts:
    p14: Path
    p15: Path | None


def _p15_cases(folder):
    from scripts import p15_bench

    if folder is None:
        raise ValueError("真实批次必须指定 --p15-corpus 并重新核对 P15 语料。")
    manifest = p15_bench.manifest()
    documents = p15_bench.corpus(folder)
    sources = manifest["sources"]
    if (
        not documents
        or not manifest["tasks"]
        or len(documents) != len(sources)
        or documents.keys() != {source["doc"] for source in sources}
    ):
        raise ValueError("P15 长卷盲测题库为空或语料不完整。")
    # Verify the frozen retrieval output too. Keep every source, including text
    # outside retrieved passages, for both exact and digit-normalized screening.
    cases = list(p15_bench.load_cases(documents))
    if [c["id"] for c in cases] != [t["id"] for t in manifest["tasks"]]:
        raise ValueError("P15 题面与冻结清单不一致。")
    manifest_sha256 = digest(manifest)
    for source in sources:
        key = source["doc"]
        cases.append(
            {
                **source,
                "manifest_sha256": manifest_sha256,
                "id": f"p15-long-{key}",
                "question": f"P15 长文原文{key}",
                "evidence": {"E1": documents[key]},
            }
        )
    return cases


def frozen_cases(corpus):
    from scripts import p14_bench

    # The single-directory API is retained for replaying historical demos.
    extended = isinstance(corpus, Holdouts)
    p15 = _p15_cases(corpus.p15) if extended else []
    if extended:
        corpus = corpus.p14
    cases = []
    p11 = [read_json(p12.ROOT / name) for name in ("p11_cases.json", "p11_challenge.json")]
    if digest(p11) != "89707a4e81caa358e2f7873a58079a9bec26f76b80e30d37f6f49746f8b5286c":
        raise ValueError("P11 留出题库摘要不符。")
    for group in p11:
        for row in group:
            cases.append(
                {**row, "question": row["issue"], "evidence": dict(enumerate(row["facts"]))}
            )
    cases.extend(p12.all_cases())
    cases.extend(p13_eval.load_cases())
    documents = p14_bench.corpus(corpus)
    # Bind gold and the entire frozen corpus independently of retrieval ranks.
    manifest = p14_bench.manifest()
    if not documents or not manifest["tasks"]:
        raise ValueError("长卷盲测题库为空。")
    for task in manifest["tasks"]:
        cases.append({**task, "evidence": {"E1": task["question"]}})
    for source in manifest["sources"]:
        key = source["doc"]
        cases.append(
            {
                **source,
                "id": f"long-{key}",
                "question": f"长文原文{key}",
                "evidence": {"E1": documents[key]},
            }
        )
    return cases + p15


def _prepare(data, trust, corpus, p15_corpus):
    if not isinstance(data, dict):
        raise ValueError("偏好批次必须为 JSON 对象。")
    extended = p15_corpus is not None or data.get("synthetic") is not True
    inputs = Holdouts(corpus, p15_corpus) if extended else corpus
    cases = frozen_cases(inputs)
    request, rows = gov.prepare(data, trust, cases, p12_train.validate_prompt_pair)
    if extended:
        request["holdouts"] = ["P11", "P12", "P13", "P14", "P15"]
    return request, rows


def pool_context(folder, corpus, p15_corpus):
    from app.services import p16_pool as pool
    from scripts import p16_holdout, p16_writing, p17_bench, p18_bench

    trust = read_json(folder / "trust.json")
    data = read_json(folder / "feedback.json")
    cases = frozen_cases(Holdouts(corpus, p15_corpus))
    cases.extend(p16_holdout.cases())
    cases.extend(
        {**row, "question": row["title"] + " " + row["focus"]} for row in p16_writing.cases()
    )
    disputes = p17_bench.cases()
    if not disputes:
        raise ValueError("P17 争点评测集为空。")
    cases.extend({**row, "question": row["focus"]} for row in disputes)
    challenges = p18_bench.cases()
    if not challenges:
        raise ValueError("P18 评测集为空。")
    cases.extend(challenges)
    request, _ = gov.prepare(data, trust, cases, p12_train.validate_prompt_pair)
    scope, keys = pool.context(folder, data, trust, request)
    return data, trust, cases, scope, keys


def review(folder, corpus, p15_corpus=None, *, training=False):
    if (folder / "panel.json").exists():
        from app.services import p16_pool as pool
        from app.services import p17_quality

        data, trust, cases, scope, keys = pool_context(folder, corpus, p15_corpus)
        selected, summary = pool.selection(folder, data, scope, keys)

        ordered, quality = p17_quality.schedule(selected["rows"])
        request, rows = gov.prepare(
            {**selected, "rows": ordered}, trust, cases, p12_train.validate_prompt_pair
        )
        request.update(
            holdouts=list(PANEL_HOLDOUTS),
            pool=summary,
            quality=quality,
        )
        return request, rows, trust
    trust = read_json(folder / "trust.json")
    data = read_json(folder / "feedback.json")
    request, rows = _prepare(data, trust, corpus, p15_corpus)
    # Historical audits may be replayed. Only the exact built-in synthetic rows
    # qualify for historical training or verification without the P16 panel.
    if training and (not data["synthetic"] or data["rows"] != demo_data()["rows"]):
        raise ValueError("真实训练及复算须经 P16 双人偏好池重新签批。")
    return request, rows, trust


def preflight(args):
    request, rows, trust = review(
        args.batch,
        args.corpus,
        getattr(args, "p15_corpus", None),
        training=args.command in ("train", "verify"),
    )
    signatures = {role: read_json(args.batch / f"{role}.json") for role in gov.ROLES}
    audit = gov.approve(request, trust, signatures)
    args.demo = audit["synthetic"]
    # P12's paired replay uses only its original twenty questions. P13–P18
    # remain contamination checks and never reach the training loop.
    return audit, rows, p12.all_cases()


def write_new(path, value):
    with path.open("x", encoding="utf-8", newline="\n") as fh:
        json.dump(value, fh, ensure_ascii=False, indent=2, allow_nan=False)
        fh.write("\n")


def sign(folder, role, key, request, trust):
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("需要 Ed25519 私钥。")
    signature = key.sign(gov.statement(request, role)).hex()
    gov.verify_role(request, trust, role, signature)
    write_new(folder / f"{role}.json", signature)


def demo_data():
    # Only the built-in fictional samples may receive automatic demo signatures.
    now = datetime.now(UTC).replace(microsecond=0)
    kinds = [
        "fact",
        "fact",
        "abstention",
        "citation",
        "citation",
        "abstention",
        "fact",
        "sequence",
        "abstention",
        "abstention",
        "fact",
        "abstention",
    ]
    rows = []
    for row, kind in zip(p12.demo_data()["rows"], kinds, strict=True):
        ids = {field: digest([field, row["id"]])[:32] for field in gov.IDS}
        rows.append({**row, **ids, "error_kind": kind, "cross_case_training": True})
    return {
        "purpose": gov.POLICY,
        "synthetic": True,
        "valid_from": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "valid_until": (now + timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rows": rows,
    }


def demo(folder, corpus, p15_corpus=None):
    keys = {role: Ed25519PrivateKey.generate() for role in gov.ROLES}
    trust = {
        "purpose": gov.POLICY,
        "keys": {role: k.public_key().public_bytes_raw().hex() for role, k in keys.items()},
        "revoked": [],
    }
    data = demo_data()
    previous = os.environ.get(gov.PIN)
    try:
        os.environ[gov.PIN] = digest(trust)
        request, _ = _prepare(data, trust, corpus, p15_corpus)
        folder.mkdir(mode=0o700, exist_ok=False)
        write_new(folder / "feedback.json", data)
        write_new(folder / "trust.json", trust)
        for role, key in keys.items():
            sign(folder, role, key, request, trust)
    finally:
        if previous is None:
            os.environ.pop(gov.PIN, None)
        else:
            os.environ[gov.PIN] = previous
    return {"synthetic": True, "trust_sha256": digest(trust), "request_sha256": digest(request)}


def run(args):
    if args.command == "demo":
        return demo(args.batch, args.corpus, getattr(args, "p15_corpus", None))
    if args.command == "impact":
        audit = read_json(args.report)["audit"]
        result = gov.impact(audit, read_json(args.trust))
        if "pool" in audit:
            from app.services import p16_pool as pool

            changed = os.getenv(pool.PIN) != audit["pool"]["panel_sha256"]
            result["panel_changed_or_unpinned"] = changed
            if changed:
                result["status"] = "quarantine"
        return result
    if args.command in {"inspect", "sign"}:
        request, _, trust = review(args.batch, args.corpus, getattr(args, "p15_corpus", None))
        if args.command == "inspect":
            return {"request_sha256": digest(request), "review": request, "required": gov.ROLES}
        if digest(request) != args.confirm_request:
            raise ValueError("待签批次已变化，请重新逐项复核。")
        try:
            key = load_pem_private_key(
                args.key.read_bytes(), password=getpass.getpass("私钥口令 ").encode()
            )
        except (ValueError, TypeError):
            raise ValueError("请核对加密 PEM 和私钥口令。") from None
        sign(args.batch, args.role, key, request, trust)
        return {"signed": args.role, "request_sha256": digest(request)}
    return p12.run(args, preflight=preflight)


def main():
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    impact = subs.add_parser("impact")
    impact.add_argument("--report", type=Path, required=True)
    impact.add_argument("--trust", type=Path, required=True)
    for name in ("demo", "inspect", "sign", "audit", "train", "verify"):
        sub = subs.add_parser(name)
        sub.add_argument("--batch", type=Path, required=True)
        sub.add_argument("--corpus", type=Path, required=True)
        sub.add_argument("--p15-corpus", type=Path, help="P15 冻结语料目录，真实批次必填")
        if name == "sign":
            sub.add_argument("--role", choices=gov.ROLES, required=True)
            sub.add_argument("--key", type=Path, required=True)
            sub.add_argument("--confirm-request", required=True)
        if name in ("train", "verify"):
            sub.add_argument("--model", type=Path, required=True)
            sub.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
            sub.add_argument("--out", type=Path, required=True)
        if name == "train":
            sub.add_argument("--epochs", type=int, default=1)
            sub.add_argument("--sft-weight", type=float, default=1.0)
            sub.add_argument("--confirm-offline-training", action="store_true", required=True)
    try:
        result = run(parser.parse_args())
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, EOFError) as err:
        parser.error(str(err) if type(err) is ValueError else "请检查签批文件、题库或运行环境。")
    print(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
