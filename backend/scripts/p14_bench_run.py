"""Local Qwen benchmark runner. Input contains questions only, no gold or original corpus."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p13_experiment


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    questions = json.loads(args.questions.read_bytes())
    if (
        not isinstance(questions, list)
        or not questions
        or any(set(q) != {"id", "question", "evidence"} for q in questions)
        or len({q["id"] for q in questions}) != len(questions)
    ):
        raise ValueError("只接受无标签题面且题号不得重复。")
    import torch

    torch.set_num_threads(4)
    torch.manual_seed(13)
    model, tokenizer = p13_experiment.load(args.model)
    answers = p13_experiment.answers(model, tokenizer, questions)
    with args.out.open("x", encoding="utf8") as out:
        json.dump(answers, out, ensure_ascii=False, indent=2, allow_nan=False)


if __name__ == "__main__":
    main()
