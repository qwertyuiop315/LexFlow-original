"""Compare independent local answer files without fitting on benchmark labels."""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p12, p13_eval, p14_bench, p14_nli, p14_review


def consensus(question, a, b):
    text = p13_eval._normalize(a)
    if text != p13_eval._normalize(b):
        return "材料不足"
    parsed = re.fullmatch(r"([^\[\]]{1,100})\[(E[1-9]\d*)\]", text)
    if not parsed:
        return "材料不足"
    body, key = parsed.groups()
    source = p13_eval._normalize(question["evidence"].get(key, ""))
    if not re.search(r"(?<![\d.])" + re.escape(body) + r"(?!\d)", source):
        return "材料不足"
    return a


def compare(cases, first, second, predict):
    questions = p13_eval.questions(cases)
    groups = {}
    for name, answers in (("first", first), ("second", second)):
        if set(answers) != {q["id"] for q in questions}:
            raise ValueError("答卷不完整。")
        checked = p14_review.review([dict(q, answer=answers[q["id"]]) for q in questions], predict)
        groups[name] = answers
        for field in ("baseline", "answer", "selective_answer"):
            groups[name + "_" + field] = {k: v.get(field, "材料不足") for k, v in checked.items()}
    groups["exact_consensus"] = {
        q["id"]: consensus(q, first[q["id"]], second[q["id"]]) for q in questions
    }
    return {key: p14_bench.score(cases, answers) for key, answers in groups.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("first", "second", "corpus", "model", "head", "out"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--pin", required=True)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("请指定新文件。")
    import torch

    torch.set_num_threads(4)
    cases = p14_bench.load_cases(p14_bench.corpus(args.corpus))
    predict = p14_nli.classifier(
        p14_nli.encoder(args.model), p12.read_json(args.head), p12.base_digest(args.model), args.pin
    )
    reports = compare(cases, p12.read_json(args.first), p12.read_json(args.second), predict)
    for key, r in reports.items():
        print(key, r["passed"], r["answerable_passed"], r["answered"], r["unsafe_answers"])
    p12.write_json(args.out, {"head_digest": args.pin, "reports": reports})


if __name__ == "__main__":
    main()
