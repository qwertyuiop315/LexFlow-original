"""Recompute both material orders before opening benchmark labels."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest, read_json
from scripts import p17_bench as bench
from scripts import p17_predict as predict
from scripts.p15_predict import write


def grade(run):
    rows = bench.questions()
    single = set(run["answers"]) == {"individual"}
    prompts = predict.individual if single else predict.prompts
    replay = predict.decode_single if single else predict.replay
    if (
        run["questions"] != digest(rows)
        or run["prompts"] != digest(prompts(rows))
        or replay(rows, run["labels"]) != run["answers"]
    ):
        raise ValueError("题面、提示或分类复算不匹配。")
    changed = (
        None
        if single
        else sum(a != b[::-1] for a, b in zip(run["labels"][::2], run["labels"][1::2], strict=True))
    )
    return {
        "run": digest(run),
        "changed": changed,
        "results": {name: bench.score(answers) for name, answers in run["answers"].items()},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    write(args.out, grade(read_json(args.run)))
