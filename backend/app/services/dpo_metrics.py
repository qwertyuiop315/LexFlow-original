"""Aggregate diagnostics only. Greedy agreement is a conservative proxy, not a legal judgment."""

import unicodedata
from statistics import mean

from .dpo_data import _check_text


def _canonical(value):
    return unicodedata.normalize("NFC", value).strip()


def generation_metrics(pairs, base, current):
    # Keep raw generations process-local, including any newly disclosed identifiers.
    totals = dict.fromkeys(
        (
            "before_chosen",
            "after_chosen",
            "before_rejected",
            "after_rejected",
            "changed",
            "lost_chosen",
            "new_rejected",
            "empty",
            "flagged",
            "unterminated",
        ),
        0,
    )
    for pair, (before, was_complete), (after, complete) in zip(pairs, base, current, strict=True):
        before, after = _canonical(before), _canonical(after)
        good, bad = _canonical(pair["chosen"]), _canonical(pair["rejected"])
        totals["before_chosen"] += before == good and was_complete
        totals["after_chosen"] += after == good and complete
        totals["before_rejected"] += before == bad
        totals["after_rejected"] += after == bad
        totals["lost_chosen"] += before == good and was_complete and (after != good or not complete)
        totals["new_rejected"] += before != bad and after == bad
        totals["changed"] += before != after
        totals["unterminated"] += not complete
        if not after:
            totals["empty"] += 1
        else:
            try:
                _check_text(after)
            except ValueError:
                totals["flagged"] += 1
    return {"pairs": len(pairs), **totals}


def diagnostics(reference, scores, lengths, beta, case_sizes):
    # Each row contains log P(chosen | prompt), log P(rejected | prompt), including EOS.
    old, new, normalized, delta, good, bad = [], [], [], [], [], []
    for (a, b), (c, d), (x, y) in zip(reference, scores, lengths, strict=True):
        old.append(a - b)
        new.append(c - d)
        normalized.append(c / x - d / y)
        delta.append(beta * ((c - d) - (a - b)))
        good.append(beta * (c - a))
        bad.append(beta * (d - b))
    if sum(case_sizes) != len(new):
        raise ValueError("案件切分与评测样本不符。")
    prior, updated = [], []
    start = 0
    for n in case_sizes:
        prior.append(mean(m > 0 for m in old[start : start + n]))
        updated.append(mean(m > 0 for m in new[start : start + n]))
        start += n
    return {
        "tokens_chosen_mean": mean(x for x, _ in lengths),
        "tokens_rejected_mean": mean(y for _, y in lengths),
        "length_normalized_wins": sum(m > 0 for m in normalized),
        "length_sign_flips": sum((m > 0) != (n > 0) for m, n in zip(new, normalized, strict=True)),
        "reward_chosen": mean(good),
        "reward_rejected": mean(bad),
        "reward_margin": mean(delta),
        "chosen_logp_drops": sum(m < 0 for m in good),
        "lost_wins": sum(m > 0 and n <= 0 for m, n in zip(old, new, strict=True)),
        "case_macro_before": mean(prior),
        "case_macro_after": mean(updated),
        "regressed_cases": sum(n < m for m, n in zip(prior, updated, strict=True)),
    }


def review_gate(scores, generation, *, independent, synthetic):
    failures = {
        "synthetic": synthetic,
        "development_split": not independent,
        "preference_regression": scores["regressed_cases"] > 0 or scores["lost_wins"] > 0,
        "no_preference_gain": scores["case_macro_after"] <= scores["case_macro_before"]
        or scores["after_dpo_loss"] >= scores["before_dpo_loss"],
        "no_generation_gain": generation["after_chosen"] <= generation["before_chosen"],
        "generation_regression": generation["lost_chosen"] > 0 or generation["new_rejected"] > 0,
        "invalid_generation": any(generation[k] for k in ("empty", "flagged", "unterminated")),
    }
    return {
        "status": "blocked" if any(failures.values()) else "manual_review_only",
        "reasons": [k for k, v in failures.items() if v],
    }
