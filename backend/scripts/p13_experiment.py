"""Research-only paired BF16 experiment. No export from, or registration in, the workbench."""

import argparse
import gc
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p12, p12_train, p13_contrasts, p13_eval


def prepare():
    cases = p13_eval.load_cases()
    combined = p12.all_cases() + cases
    audit, rows = p13_contrasts.audited(combined)
    p12.validate_dataset(p12.demo_data(), {}, combined)
    for row in rows:
        p12_train.validate_prompt_pair(row)
    return audit, rows, p13_eval.questions(cases)


def load(folder):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    options = {"local_files_only": True, "trust_remote_code": False}
    tokenizer = AutoTokenizer.from_pretrained(folder, **options)
    model = AutoModelForCausalLM.from_pretrained(
        folder, use_safetensors=True, torch_dtype=torch.bfloat16, **options
    )
    return model.requires_grad_(False).eval().to("cuda"), tokenizer


def answers(model, tokenizer, questions):
    import torch
    from transformers import GenerationConfig

    examples = p12.demo_data()["rows"][:3]
    encoded = [
        (item["id"], p12_train.encode_prompt(tokenizer, p12.prompt_for(item), examples))
        for item in questions
    ]
    encoded.sort(key=lambda pair: len(pair[1]))
    if len(encoded[-1][1]) + 96 > min(
        4096, tokenizer.model_max_length, model.config.max_position_embeddings
    ):
        raise ValueError("评测题目超出窗口，禁止静默截断。")
    eos = tokenizer.eos_token_id
    config = GenerationConfig(
        do_sample=False, max_new_tokens=96, eos_token_id=eos, pad_token_id=eos
    )
    result = {}
    with torch.inference_mode():
        for offset in range(0, len(encoded), 4):
            batch = encoded[offset : offset + 4]
            width = max(len(ids) for _, ids in batch)
            ids = torch.tensor(
                [[eos] * (width - len(t)) + t for _, t in batch], device=model.device
            )
            mask = torch.tensor(
                [[0] * (width - len(t)) + [1] * len(t) for _, t in batch], device=model.device
            )
            output = model.generate(ids, attention_mask=mask, generation_config=config)
            for (key, _), tokens in zip(batch, output[:, width:], strict=True):
                result[key] = tokenizer.decode(tokens, skip_special_tokens=True).strip()
    return result


def run(model_dir, out, verify):
    import torch
    import transformers

    if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
        raise ValueError("实验要求 CUDA BF16。")
    if not verify and (out.exists() or out.resolve().is_relative_to(model_dir.resolve())):
        raise ValueError("请使用基座以外的全新输出目录。")
    audit, rows, questions = prepare()
    torch.set_num_threads(4)
    torch.manual_seed(13)
    torch.use_deterministic_algorithms(True)
    fingerprint = p12.base_digest(model_dir)
    if verify:
        saved = p12.check_binding(out, audit, fingerprint)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "experiment"
        adapter = (out if verify else stage) / "adapter"
        model, tokenizer = load(model_dir)
        if not verify:
            stats = p12_train.train(model, tokenizer, rows, adapter, epochs=1, sft_weight=1.0)
            stats["peak_allocated"] = torch.cuda.max_memory_allocated()
            print("adapter reloaded", stats, flush=True)
            del model
            gc.collect()
            model, tokenizer = load(model_dir)
        baseline = answers(model, tokenizer, questions)
        print("completed base", len(baseline), flush=True)
        p12_train.load_adapter(model, adapter)
        tuned = answers(model, tokenizer, questions)
        if prepare()[0] != audit or p12.base_digest(model_dir) != fingerprint:
            raise ValueError("模型或实验输入已改变。")
        generated = {"base": baseline, "candidate": tuned}
        if verify:
            if generated != saved["answers"] or saved != p12.check_binding(out, audit, fingerprint):
                raise ValueError("跨进程生成不一致。")
            print("verified", p12.digest(generated))
            return
        report = {
            "audit": audit,
            "model_sha256": fingerprint,
            "adapter_sha256": p12.base_digest(adapter),
            "answers": generated,
            "training": stats,
            "status": "blocked_synthetic",
            "torch": str(torch.__version__),
            "transformers": transformers.__version__,
            "device": torch.cuda.get_device_name(),
            "frozen_dtype": "bfloat16",
            "adapter_dtype": "float32",
            "seed": 13,
        }
        p12.write_json(stage / "report.json", report)
        stage.rename(out)
        print("completed", p12.digest(generated))


def main():
    os.environ["CUBLAS_WORKSPACE_CONFIG"] = ":4096:8"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--confirm-offline-training", action="store_true")
    args = parser.parse_args()
    run(args.model, args.out, args.verify)


if __name__ == "__main__":
    main()
