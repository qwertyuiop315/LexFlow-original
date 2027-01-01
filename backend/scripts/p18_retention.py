"""P18 in-memory synthetic retention experiment. No adapter export or deployment."""

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import ROW_FIELDS, digest
from app.services.p17_quality import POLICY
from scripts import p12, p12_train, p14_feedback

EPOCHS = 3
LR = 0.0001


def margins(pairs, values):
    result = [
        (a - b, a / len(pair[1]) - b / len(pair[2]))
        for pair, (a, b) in zip(pairs, values, strict=True)
    ]
    if not result or not all(math.isfinite(v) for row in result for v in row):
        raise ValueError("偏好集为空或分数非有限。")
    return result


def stats(scores):
    return {
        "total": len(scores),
        "wins": sum(a > 0 for a, b in scores),
        "token_wins": sum(b > 0 for a, b in scores),
        "mean_token_margin": math.fsum(b for a, b in scores) / len(scores),
    }


def regressions(base, current):
    return sum((a > 0 >= c or b > 0 >= d) for (a, b), (c, d) in zip(base, current, strict=True))


def hard_replay(base, current):
    # Never look up dev or benchmark examples. Replay each eligible row at most once.
    priority = []
    for i, (prev, now) in enumerate(zip(base, current, strict=True)):
        if min(now) <= 0:
            priority.append((-regressions([prev], [now]), now[1], now[0], i))
    return [v[-1] for v in sorted(priority)[: math.ceil(len(current) / 4)]]


def dev_rank(base, current):
    s = stats(current)
    return (-regressions(base, current), s["wins"], s["token_wins"], s["mean_token_margin"])


def objective(values, reference, chosen_length):
    from torch.nn import functional as F

    good, bad = values
    delta = (good - bad) - (reference[0] - reference[1])
    dpo = -F.logsigmoid(p12_train.BETA * delta)
    anchor = F.relu((reference[0] - good) / chosen_length).square()
    if reference[0] > reference[1]:
        anchor = anchor + F.relu(-p12_train.BETA * delta).square()
    return dpo - 0.25 * good / chosen_length + anchor


def fit(model, training, dev, recheck):
    import torch

    @torch.no_grad()
    def scores(part):
        return torch.stack([p12_train._pair_logp(model, pair) for pair in part])

    refs = scores(training)
    base = margins(training, refs.tolist())
    baseline = margins(dev, scores(dev).tolist())
    params = p12_train._install(model)
    initial = {k: p.detach().clone() for k, p in params.items()}
    optimizer = torch.optim.AdamW(params.values(), lr=LR)
    history = []
    best = None
    current = base
    for epoch in range(1, EPOCHS + 1):
        recheck()
        replay = hard_replay(base, current)
        for i in [*range(len(training)), *replay]:
            pair = training[i]
            optimizer.zero_grad(set_to_none=True)
            loss = objective(p12_train._pair_logp(model, pair), refs[i], len(pair[1]))
            if not torch.isfinite(loss):
                raise ValueError("训练损失非有限。")
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params.values(), 1.0, error_if_nonfinite=True)
            optimizer.step()
        current = margins(training, scores(training).tolist())
        validation = margins(dev, scores(dev).tolist())
        rank = dev_rank(baseline, validation)
        history.append(
            {
                "epoch": epoch,
                "train": stats(current),
                "dev": stats(validation),
                "dev_lost": -rank[0],
                "replay_count": len(replay),
            }
        )
        if best is None or rank > best:
            best = rank
            chosen = epoch
            snapshot = {k: p.detach().clone() for k, p in params.items()}
    result = {
        "base_train": stats(base),
        "base_dev": stats(baseline),
        "epochs": history,
        "candidate_epoch": chosen,
        "dev_improved": best > dev_rank(baseline, baseline),
    }

    def restore(state):
        with torch.no_grad():
            for k, p in params.items():
                p.copy_(state[k])

    restore(initial)
    return result, lambda: restore(snapshot)


def gate(selection, before, after):
    review = p12.compare(before, after, synthetic=True)
    if not selection["dev_improved"]:
        review["reasons"].append("dev_not_improved")
    for key in ("initial", "holdout"):
        paired = p12.compare(before["cohorts"][key], after["cohorts"][key], synthetic=True)
        review[key] = {k: paired[k] for k in ("lost", "gained")}
        if paired["lost"]:
            review["reasons"].append(key + "_regression")
    return review


def run(args):
    audit, rows, cases = p14_feedback.preflight(args)
    if (
        audit.get("synthetic") is not True
        or audit.get("quality", {}).get("policy") != POLICY
        or audit.get("holdouts") != list(p14_feedback.PANEL_HOLDOUTS)
        or not args.confirm_offline_training
    ):
        raise ValueError("仅允许确认过的 P18 签批合成演练。")
    allowed = [{k: r[k] for k in ROW_FIELDS} for r in p14_feedback.demo_data()["rows"]]
    if not rows or any(row not in allowed for row in rows):
        raise ValueError("仅允许内置虚构偏好。")
    import torch

    torch.manual_seed(12)
    torch.use_deterministic_algorithms(True)
    torch.set_num_threads(4)
    fingerprint = p12.base_digest(args.model)

    def recheck():
        if p14_feedback.preflight(args)[0] != audit:
            raise ValueError("授权或题集已改变。")

    model, tokenizer = p12.load_base(args.model, "cpu")
    limit = min(1024, tokenizer.model_max_length, model.config.max_position_embeddings)
    training, dev = p12_train._encode_rows(tokenizer, rows, limit)
    if not dev:
        raise ValueError("缺少独立开发集。")
    selection, activate = fit(model, training, dev, recheck)
    print("Dev selection complete", selection, flush=True)
    recheck()
    before = p12.evaluate(model, tokenizer, cases, False)
    recheck()
    activate()
    after = p12.evaluate(model, tokenizer, cases, False)
    if p12.base_digest(args.model) != fingerprint:
        raise ValueError("基座已改变。")
    recheck()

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

    return {
        "version": "p18-retention-v1",
        "synthetic": True,
        "audit_sha256": digest(audit),
        "model_sha256": fingerprint,
        "seed": 12,
        "lr": LR,
        "selection": selection,
        "base": summary(before),
        "candidate": summary(after),
        "review": gate(selection, before, after),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("batch", "corpus", "p15-corpus", "model", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--confirm-offline-training", action="store_true", required=True)
    parser.set_defaults(command="train")
    args = parser.parse_args()
    if args.out.exists():
        raise FileExistsError(args.out)
    p14_feedback.write_new(args.out, run(args))


if __name__ == "__main__":
    main()
