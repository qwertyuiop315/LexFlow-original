"""Exploratory post-evaluation routing. Requires independent validation before use."""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p15_predict as engine


def route(rows, proposals):
    """Use the existing planner for arithmetic and require one verbatim quote otherwise."""
    results = engine.run(rows, [proposals])
    for row in rows:
        uid = row["id"]
        if results["decisions"][uid]["operation"] != "extract":
            continue
        decision = {"status": "withheld", "answer": "材料不足", "operation": "literal", "spans": []}
        results["decisions"][uid] = decision
        match = re.fullmatch(r"([^\[\]\r\n]{1,100})\[(E[1-9]\d?)\]。?", proposals[uid].strip())
        if not match:
            continue
        value, key = match.groups()
        source = row["evidence"].get(key, "")
        if not value.strip() or value == "材料不足" or source.count(value) != 1:
            continue
        start = source.index(value)
        end = start + len(value)
        if (start and value[0].isdigit() and source[start - 1].isdigit()) or (
            end < len(source) and value[-1].isdigit() and source[end].isdigit()
        ):
            continue
        decision.update(
            status="review_required",
            answer=f"{value}[{key}]",
            spans=[{"key": key, "start": start, "end": end, "text": value}],
        )
    return {k: d["answer"] for k, d in results["decisions"].items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("input", "proposal", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    engine.write(args.out, route(engine.read_json(args.input), engine.read_json(args.proposal)))


if __name__ == "__main__":
    main()
