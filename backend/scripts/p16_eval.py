"""Compare offline arithmetic plans against frozen P15 replay and synthetic contrasts."""

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from app.services.p16_plan import intent
from scripts import p13_eval, p15_bench, p15_predict, p16_holdout, p16_planner


def datasets(corpus):
    contrasts = p16_holdout.cases()
    original = p15_bench.load_cases(p15_bench.corpus(corpus))
    real = [c for c in original if intent(c["question"])]
    rows = p16_holdout.inputs(contrasts)
    for c in real:
        rows.append(
            {
                **p13_eval.questions([c])[0],
                "documents": {k: h[0] for k, h in zip(c["evidence"], c["hits"], strict=True)},
            }
        )
    return rows, {
        "contrasts": contrasts,
        "regression": [c for c in original if c["kind"] == "reasoning"],
    }


def score(rows, groups, bundle):
    results = p16_planner.replay(rows, bundle)
    if digest(results) != digest(bundle["results"]):
        raise ValueError("原文复算不符。")
    reference = p15_predict.run(rows, [])["decisions"]
    summary = {
        "input_digest": digest(rows),
        "model_digest": bundle["model_digest"],
        "bundle_digest": digest(bundle),
    }
    expected = {c["id"] for group in groups.values() for c in group}
    summary["misrouted"] = sorted(set(results) - expected)
    summary["missed"] = sorted(expected - set(results))
    for c in groups["regression"]:
        if c["id"] in results:
            continue
        if intent(c["question"]):
            raise ValueError("缺少作答计划。")
        results[c["id"]] = {"answer": "材料不足", "reason": "unrouted"}
        reference[c["id"]] = p15_predict.one(
            {**p13_eval.questions([c])[0], "documents": dict.fromkeys(c["evidence"], c["doc"])}
        )
    fallback = {
        uid: results[uid] if dec["answer"] == "材料不足" else dec for uid, dec in reference.items()
    }
    summary["constrained"] = bundle.get("constrained")
    for name, cases in groups.items():
        section = {}
        for label, data in [
            ("planned", results),
            ("rules", reference),
            ("fallback_exploratory", fallback),
        ]:
            answers = {c["id"]: data[c["id"]]["answer"] for c in cases}
            section[label] = {**p13_eval.score(cases, answers), "answers_digest": digest(answers)}
        section["outcomes"] = dict(Counter(results[c["id"]]["reason"] for c in cases))
        section["changed"] = {k: [] for k in ("gained", "lost")}
        for x, y in zip(section["planned"]["rows"], section["rules"]["rows"], strict=True):
            if x["passed"] != y["passed"]:
                section["changed"]["gained" if x["passed"] else "lost"].append(x["id"])
        summary[name] = section
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("corpus", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--plans", type=Path)
    args = parser.parse_args()
    rows, groups = datasets(args.corpus)
    p15_predict.write(args.out, score(rows, groups, read_json(args.plans)) if args.plans else rows)


if __name__ == "__main__":
    main()
