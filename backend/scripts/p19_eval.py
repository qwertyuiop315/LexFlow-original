"""Compare conservative structural ranking with both P18 selectors on the same votes."""

import argparse
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import p19_rank as rank
from app.services.p12_governance import digest, read_json
from scripts import p18_eval as prev
from scripts import p19_contrasts, p19_stability
from scripts.p15_predict import write


def selector(rows, trace, model):
    votes = {}
    for q in rows:
        uid = q["id"]
        lookup = {rank.norm(q["evidence"][k]): v["votes"] for k, v in trace[uid].items()}
        if len(lookup) != 5:
            raise ValueError("材料归一化后无法唯一对齐")
        votes[uid] = (rank.norm(q["focus"]), lookup)

    def select(q):
        focus, lookup = votes[q["id"]]
        ev = {k: q["evidence"][k] for k in prev.predict.KEYS}
        if rank.norm(q["focus"]) != focus or {rank.norm(t) for t in ev.values()} != set(lookup):
            raise ValueError("投票与材料不匹配")
        a, b = ({k: lookup[rank.norm(t)][i] for k, t in ev.items()} for i in range(2))
        return rank.decide(q["focus"], ev, a, b, model)

    return select


def grade(run):
    original = prev.grade(run)
    train, test = prev.split(prev.new.cases())
    train += p19_contrasts.rows()
    prev.split(train + test)
    rows = prev.old.questions() + [
        q for q in prev.new.questions() if q["id"] in {r["id"] for r in test}
    ]
    held = {rank.norm(t) for q in rows for t in (q["focus"], *q["evidence"].values())}
    if any(rank.norm(t) in held for r in train for t in (r["question"], *r["evidence"].values())):
        raise ValueError("拟合数据与回归题重叠")
    model = rank.fit(train)
    select = selector(rows, original["trace"], model)
    answers = {}
    trace = {}
    for q in rows:
        answers[q["id"]], trace[q["id"]] = select(q)
    scores = original["results"]
    for name, group in [("p17", prev.old.cases()), ("p18", test)]:
        base = scores[name]["rules"]
        subset = {q["id"]: answers[q["id"]] for q in group}
        scores[name]["structural"] = prev.old.score_tasks(
            group, subset, base["version"], base["input_digest"], base["gold_digest"]
        )
        if digest(group) != base["gold_digest"]:
            raise ValueError("标注摘要不匹配")
    stability = p19_stability.check(rows, lambda row: select(row)[0])
    gate = prev.gate(
        {k: {"rules": v["rules"], "ranked": v["structural"]} for k, v in scores.items()}
    )
    if not stability["stable"]:
        gate["status"] = "blocked"
        gate["failures"]["stability"] = True
    return {
        "version": "p19.1",
        "synthetic": True,
        "run": digest(run),
        "model": run["model"],
        "ranker": asdict(model),
        "signals": rank.SIGNALS,
        "results": scores,
        "trace": trace,
        "answers": answers,
        "stability": stability,
        "gate": gate,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write(args.out, grade(read_json(args.run)))
