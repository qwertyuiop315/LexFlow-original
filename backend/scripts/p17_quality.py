"""Offline margin diagnostics for signed preferences, with optional candidate replay."""

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest
from app.services.p17_quality import POLICY, difficulty
from scripts import p12, p12_train, p14_feedback


def summarize(rows, lineage, scores):
    """Only training misses are identifiable. Development examples stay aggregate."""
    result = {}
    for split in ("train", "dev"):
        group = [
            (r, source) for r, source in zip(rows, lineage, strict=True) if r["split"] == split
        ]
        misses = []
        raw = []
        normalized = []
        for (row, item), (good, bad, n_good, n_bad) in zip(group, scores[split], strict=True):
            if not (math.isfinite(good) and math.isfinite(bad) and n_good > 0 and n_bad > 0):
                raise ValueError("偏好得分或长度无效。")
            margin = good - bad
            length_margin = good / n_good - bad / n_bad
            raw.append(margin)
            normalized.append(length_margin)
            if split == "train" and margin <= 0:
                misses.append(
                    {
                        "row_sha256": item["row_sha256"],
                        "cue": difficulty(row),
                        "margin": margin,
                        "per_token_margin": length_margin,
                    }
                )
        result[split] = {
            "total": len(group),
            "wins": sum(v > 0 for v in raw),
            "per_token_wins": sum(v > 0 for v in normalized),
            "mean_margin": math.fsum(raw) / len(group),
            "mean_per_token_margin": math.fsum(normalized) / len(group),
        }
        if split == "train":
            result[split]["misses"] = sorted(misses, key=lambda x: (x["margin"], x["row_sha256"]))
    return result


def _measure(model, tokenizer, rows, lineage):
    import torch

    limit = min(1024, tokenizer.model_max_length, model.config.max_position_embeddings)
    parts = p12_train._encode_rows(tokenizer, rows, limit)
    scores = {}
    with torch.no_grad():
        for split, part in zip(("train", "dev"), parts, strict=True):
            scores[split] = [
                (*p12_train._pair_logp(model, pair).tolist(), len(pair[1]), len(pair[2]))
                for pair in part
            ]
    return summarize(rows, lineage, scores)


def analyze(args):
    audit, rows, _ = p14_feedback.preflight(args)
    if audit.get("quality", {}).get("policy") != POLICY or audit.get("holdouts") != list(
        p14_feedback.PANEL_HOLDOUTS
    ):
        raise ValueError("需要经 P17 质量审核并绑定 P11 至 P18 的偏好池。")
    import torch

    torch.manual_seed(12)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(4)
    fingerprint = p12.base_digest(args.model)

    def recheck():
        if p14_feedback.preflight(args)[0] != audit:
            raise ValueError("授权或评测集已改变。")

    def run(folder):
        model, tokenizer = p12.load_base(args.model, "cpu")
        recheck()
        if folder is not None:
            p12_train.load_adapter(model, folder / "adapter")
        return _measure(model, tokenizer, rows, audit["lineage"])

    result = {
        "audit_sha256": digest(audit),
        "model_sha256": fingerprint,
        "synthetic": audit["synthetic"],
        "diagnostic_only": True,
        "base": run(None),
        "candidates": [],
    }
    for folder in args.candidate:
        prior = p12.check_binding(folder, audit, fingerprint)
        metrics = run(folder)
        if p12.check_binding(folder, audit, fingerprint) != prior:
            raise ValueError("候选运行期间发生变化。")
        result["candidates"].append({"adapter_sha256": prior["adapter_sha256"], **metrics})
    if p12.base_digest(args.model) != fingerprint:
        raise ValueError("基座运行期间发生变化。")
    recheck()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("batch", "corpus", "p15-corpus", "model"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--candidate", type=Path, action="append", default=[])
    parser.set_defaults(command="audit")
    try:
        result = analyze(parser.parse_args())
    except (KeyError, TypeError, ValueError, RuntimeError, OSError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else "检查离线模型、审核记录和本机依赖。")
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
