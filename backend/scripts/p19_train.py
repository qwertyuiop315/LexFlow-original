"""Train only the signed, in-tree synthetic P19 curriculum. No adapter output."""

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import ROW_FIELDS, digest
from app.services.p17_quality import schedule
from scripts import p12, p12_train, p14_feedback, p18_retention


def admitted(audit, rows, originals):
    """Require the signed accepted subset to exactly match the built-in curriculum."""
    if audit.get("synthetic") is not True or audit.get("holdouts") != list(
        p14_feedback.PANEL_HOLDOUTS
    ):
        raise ValueError("需要绑定完整评测集的合成演练。")
    pool = audit.get("pool", {})
    controls = p14_feedback.demo_data()["rows"][:2]
    if (
        pool.get("submitted") != len(originals) + 2
        or pool.get("deferred")
        != [
            {"row_sha256": digest(r), "reason": why}
            for r, why in zip(controls, ("disputed", "hold"), strict=True)
        ]
        or pool.get("accepted") != len(originals)
    ):
        raise ValueError("偏好池与内置演练不匹配。")
    expected, quality = schedule(originals)
    if (
        quality != audit.get("quality")
        or [digest(r) for r in expected] != [v["row_sha256"] for v in audit["lineage"]]
        or rows != [{k: r[k] for k in ROW_FIELDS} for r in expected]
    ):
        raise ValueError("签批与内置偏好内容、顺序或来源不一致。")
    partitions = {}
    for split, minimum in [("train", 64), ("dev", 12)]:
        part = [r for r in expected if r["split"] == split]
        if len(part) < minimum or len(part) != audit[split]:
            raise ValueError("训练或开发样本数不足。")
        partitions[split] = {r["family_id"] for r in part}
    if partitions["train"] & partitions["dev"]:
        raise ValueError("关联样本跨分区。")
    return [r for r in expected if r["split"] == "dev"]


def preflight(args):
    from scripts import p19_data

    if not args.confirm_offline_training:
        raise ValueError("需要明确确认离线训练。")
    audit, rows, cases = p14_feedback.preflight(args)
    dev = admitted(audit, rows, p19_data.rows())
    return audit, rows, cases, dev


def generation(model, tokenizer, dev):
    """Free decoding diagnostic only. No answer or task text enters the report."""
    outcomes = []
    for row in dev:
        lines = row["prompt"].splitlines()
        evidence = {}
        for line in lines[1:-2]:
            key, text = line.split(" ", 1)
            evidence[key[1:-1]] = text
        case = {"question": lines[-1], "evidence": evidence}
        if p12.prompt_for(case) != row["prompt"]:
            raise ValueError("重建问题与签批原文不一致。")
        answer = p12.generate(model, tokenizer, case, guided=False)

        normalized = answer.removesuffix("。")

        outcomes.append(
            {
                "kind": row["error_kind"],
                "chosen": normalized == row["chosen"].removesuffix("。"),
                "rejected": normalized == row["rejected"].removesuffix("。"),
                "answer": digest(answer),
            }
        )

    def counts(group):
        return {
            "total": len(group),
            "chosen": sum(r["chosen"] for r in group),
            "rejected": sum(r["rejected"] for r in group),
        }

    return {
        **counts(outcomes),
        "digest": digest(outcomes),
        "by_kind": {
            kind: counts([r for r in outcomes if r["kind"] == kind])
            for kind in sorted({r["kind"] for r in outcomes})
        },
    }


def summary(report):
    return {
        **{
            k: report[k]
            for k in (
                "total",
                "passed",
                "answers_sha256",
                "cases_sha256",
                "wrong_numbers",
                "false_abstentions",
            )
        },
        **{k: r["passed"] for k, r in report["cohorts"].items()},
    }


def run(args):
    audit, rows, cases, dev = preflight(args)

    def recheck():
        if preflight(args) != (audit, rows, cases, dev):
            raise ValueError("签批、训练内容或评测集发生变化。")

    if args.device == "cuda":
        os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    import torch
    import transformers

    if args.device == "cuda":
        if not torch.cuda.is_available():
            raise ValueError("CUDA 不可用。")
        torch.backends.cuda.enable_flash_sdp(False)
        torch.backends.cuda.enable_mem_efficient_sdp(False)
        torch.backends.cuda.enable_math_sdp(True)
    torch.manual_seed(12)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(4)
    fingerprint = p12.base_digest(args.model)
    model, tokenizer = p12.load_base(args.model, args.device)
    limit = min(1024, tokenizer.model_max_length, model.config.max_position_embeddings)
    training, validation = p12_train._encode_rows(tokenizer, rows, limit)
    print("Training", len(training), "dev", len(validation), flush=True)
    selection, activate = p18_retention.fit(model, training, validation, recheck)
    print("Selected epoch", selection["candidate_epoch"], flush=True)

    def evaluate():
        recheck()
        result = p12.evaluate(model, tokenizer, cases, False)
        return result, generation(model, tokenizer, dev)

    before, base_dev = evaluate()
    activate()
    after, new_dev = evaluate()
    if p12.base_digest(args.model) != fingerprint:
        raise ValueError("基座已改变。")
    recheck()
    return {
        "version": "p19-synthetic-v1",
        "synthetic": True,
        "audit_sha256": digest(audit),
        "model_sha256": fingerprint,
        "dataset": {
            k: audit[k]
            for k in ("train", "dev", "errors", "sources", "families", "eval_sha256", "holdouts")
        },
        "device": args.device,
        "torch": str(torch.__version__),
        "transformers": transformers.__version__,
        "seed": 12,
        "lr": p18_retention.LR,
        "selection": selection,
        "base": summary(before),
        "candidate": summary(after),
        "dev_generation": {"base": base_dev, "candidate": new_dev},
        "review": p18_retention.gate(selection, before, after),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("batch", "corpus", "p15-corpus", "model", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--confirm-offline-training", action="store_true", required=True)
    parser.set_defaults(command="train")
    args = parser.parse_args()
    if args.out.exists() or any(
        args.out.resolve().is_relative_to(path.resolve())
        for path in (args.batch, args.model, args.corpus, args.p15_corpus)
    ):
        parser.error("请在输入目录外选用新的输出文件。")
    p14_feedback.write_new(args.out, run(args))


if __name__ == "__main__":
    main()
