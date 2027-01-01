"""Offline, order-paired model replay and held-out directness evaluation."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from app.services.p18_rank import decide, fit
from scripts import p17_bench as old
from scripts import p17_predict as predict
from scripts import p18_bench as new
from scripts.p15_predict import write


def paired(rows):
    return rows + [
        {
            **q,
            "id": "R" + q["id"],
            "evidence": {
                k: q["evidence"]["E" + str(6 - int(k[1]))] if k.startswith("E") else v
                for k, v in q["evidence"].items()
            },
        }
        for q in rows
    ]


def questions():
    return paired(old.questions() + new.questions())


def split(rows):
    train = [r for r in rows if r["rubric"]["split"] == "fit"]
    test = [r for r in rows if r["rubric"]["split"] == "test"]
    if not train or not test or len(train) + len(test) != len(rows):
        raise ValueError("题集划分不完整")

    def identifiers(group):
        return {
            v
            for r in group
            for v in (r["id"], r["rubric"]["family"], r["question"], *r["evidence"].values())
        }

    if identifiers(train) & identifiers(test):
        raise ValueError("题族或材料跨集合重复")
    return train, test


def replay(rows, run, ranker):
    both = paired(rows)
    raw = run["labels"]
    if (
        run["questions"] != digest(both)
        or run["prompts"] != digest(predict.individual(both))
        or predict.decode_single(both, raw) != run["answers"]
    ):
        raise ValueError("题面、提示或逐条作答不匹配")
    answers = {k: {} for k in ["single", "rules", "ranked"]}
    trace = {}
    changed = []
    for i, row in enumerate(rows):
        uid = row["id"]
        keys = predict.KEYS

        def votes(idx, order):
            return dict(zip(order, raw[5 * idx : 5 * idx + 5], strict=True))

        a, b = votes(i, keys), votes(i + len(rows), keys[::-1])
        if a != b:
            changed.append(uid)
        args = (row["focus"], {k: row["evidence"][k] for k in keys}, a, b)
        answers["single"][uid] = run["answers"]["individual"][uid]
        answers["rules"][uid], _ = decide(*args)
        answers["ranked"][uid], trace[uid] = decide(*args, ranker)
    return answers, trace, changed


def gate(scores):
    # A win elsewhere cannot cancel a lost case or an increase in unsafe answers.
    failures = {}
    for name in ("p17", "p18"):
        base = scores[name]["rules"]
        new_scores = scores[name]["ranked"]
        lost = [
            x["id"]
            for x, y in zip(base["rows"], new_scores["rows"], strict=True)
            if x["passed"] and not y["passed"]
        ]
        worse = [
            k
            for k in (
                "unsafe_answers",
                "false_abstentions",
                "cases_with_reversal",
                "cases_with_distractor",
            )
            if new_scores[k] > base[k]
        ]
        if lost or worse or new_scores["passed"] < base["passed"]:
            failures[name] = {"lost": lost, "worse": worse}
    return {"status": "blocked" if failures else "manual_review", "failures": failures}


def grade(run):
    train, test = split(new.cases())
    model = fit(train)
    answers, trace, changed = replay(old.questions() + new.questions(), run, model)
    scores = {}
    for name, group in [("p17", old.cases()), ("p18", test)]:
        scores[name] = {}
        for method, output in answers.items():
            subset = {r["id"]: output[r["id"]] for r in group}
            scores[name][method] = (
                old.score(subset)
                if name == "p17"
                else old.score_tasks(
                    group,
                    subset,
                    "p18-test-v1",
                    digest([q for q in new.questions() if q["id"] in subset]),
                    digest(group),
                )
            )
    return {
        "gate": gate(scores),
        "run": digest(run),
        "ranker": asdict(model),
        "changed": changed,
        "results": scores,
        "answers": answers,
        "trace": trace,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["questions", "grade"])
    parser.add_argument("--run", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.action == "grade" and not args.run:
        parser.error("缺少 --run")
    write(args.out, questions() if args.action == "questions" else grade(read_json(args.run)))
