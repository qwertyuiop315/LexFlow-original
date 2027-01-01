"""Run a local BF16 baseline with the frozen P13 prompt and no answer labels."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p12, p13_experiment, p15_predict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("model", "input", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--batch", type=int, choices=(1, 2, 3, 4), default=2)
    args = parser.parse_args()
    rows = p12.read_json(args.input)
    if args.out.exists() or any(set(r) != {"id", "question", "evidence"} for r in rows):
        parser.error("请使用无标签题面与新输出路径。")
    p15_predict.validate([{**r, "documents": dict.fromkeys(r["evidence"], "local")} for r in rows])
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(4)
    options = {"local_files_only": True, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(args.model, **options)
    model = (
        AutoModelForCausalLM.from_pretrained(
            args.model,
            torch_dtype=torch.bfloat16,
            use_safetensors=True,
            device_map={"": "cuda"},
            **options,
        )
        .eval()
        .requires_grad_(False)
    )
    rows.sort(key=lambda r: sum(map(len, r["evidence"].values())))
    answers = {}
    for i in range(0, len(rows), args.batch):
        answers.update(p13_experiment.answers(model, tokenizer, rows[i : i + args.batch]))
        if i % 40 == 0:
            print(len(answers), len(rows), flush=True)
    p15_predict.write(args.out, answers)
    print("model", p12.base_digest(args.model), "answers", p12.digest(answers))


if __name__ == "__main__":
    main()
