"""Offline selection from two independently supplied sets of per-material votes."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import p19_rank as rank
from app.services.p12_governance import digest, read_json
from scripts import p18_bench, p19_contrasts
from scripts.p15_predict import write


def fitted():
    return rank.fit(
        [r for r in p18_bench.cases() if r["rubric"]["split"] == "fit"] + p19_contrasts.rows()
    )


def select(task):
    if not isinstance(task, dict) or set(task) != {"focus", "evidence", "forward", "reverse"}:
        raise ValueError("仅接受主张、材料及两次逐条投票")
    ev = task["evidence"]
    if (
        not all(isinstance(task[k], dict) for k in ("evidence", "forward", "reverse"))
        or not 1 <= len(ev) <= 128
        or any(
            not isinstance(k, str)
            or not k.startswith("E")
            or not k[1:].isascii()
            or not k[1:].isdigit()
            for k in ev
        )
    ):
        raise ValueError("材料编号或数量无效")
    if any(
        not isinstance(s, str) or not s.strip() or len(s) > 4096
        for s in [task["focus"], *ev.values()]
    ):
        raise ValueError("主张或材料内容无效")
    model = fitted()
    answer, trace = rank.decide(task["focus"], ev, task["forward"], task["reverse"], model)
    # Rank for review, never force a top-k cutoff or fill missing sides.
    order = sorted(
        trace, key=lambda k: (bool(trace[k]["reasons"]), trace[k]["penalty"], trace[k]["source"], k)
    )
    return {
        "input": digest(task),
        "training": model.training,
        "status": "manual_review",
        "answer": answer,
        "order": order,
        "trace": trace,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write(args.out, select(read_json(args.input)))
