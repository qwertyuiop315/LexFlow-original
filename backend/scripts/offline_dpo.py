"""Offline, CPU-only preference tuning. Never registers a model with the application."""

import argparse
import hashlib
import json
import math
import os
import sys
from pathlib import Path

os.environ.update(
    HF_HUB_OFFLINE="1",
    TRANSFORMERS_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    TOKENIZERS_PARALLELISM="false",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.dpo_data import load_package, synthetic_package
from app.services.dpo_metrics import diagnostics, generation_metrics, review_gate


def sft_weight(value):
    weight = float(value)
    if not 0 <= weight <= 1:
        raise argparse.ArgumentTypeError("SFT weight must be finite and between 0 and 1")
    return weight


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def base_digest(folder):
    h = hashlib.sha256()
    for p in sorted(folder.iterdir()):
        if p.suffix in {".json", ".safetensors", ".model", ".txt"} and p.is_file():
            h.update(p.name.encode())
            h.update(bytes.fromhex(digest(p)))
    return h.hexdigest()


def write_json(path, data):
    path.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def train(args, data):
    import torch
    import transformers as hf
    from safetensors import safe_open
    from safetensors.torch import load_file, save_file
    from torch import nn

    torch.set_num_threads(2)
    torch.manual_seed(11)
    torch.use_deterministic_algorithms(True)
    folder = args.model.resolve(strict=True)
    if not folder.is_dir() or not any(folder.glob("*.safetensors")):
        raise ValueError("请指定本地 safetensors 模型目录。")
    original = base_digest(folder)
    options = {"local_files_only": True, "trust_remote_code": False}
    config = hf.AutoConfig.from_pretrained(folder, **options)
    seq = config.is_encoder_decoder
    tokenizer = hf.AutoTokenizer.from_pretrained(folder, **options)
    if tokenizer.eos_token_id is None:
        raise ValueError("需要 EOS 标记。")
    model_cls = hf.AutoModelForSeq2SeqLM if seq else hf.AutoModelForCausalLM
    model = model_cls.from_pretrained(
        folder, use_safetensors=True, torch_dtype=torch.float32, **options
    )
    model.requires_grad_(False).eval()
    limit = min(512, tokenizer.model_max_length, getattr(config, "max_position_embeddings", 512))

    def encode(pair):
        tokens = tokenizer.encode(pair["prompt"], add_special_tokens=False)
        if not tokens or not set(tokens).isdisjoint(tokenizer.all_special_ids):
            raise ValueError("问题包含特殊或未知词元。")
        question = tokenizer.encode(pair["prompt"], add_special_tokens=seq)
        if not seq and tokenizer.bos_token_id is not None:
            question.insert(0, tokenizer.bos_token_id)
        answers = [
            tokenizer.encode(pair[k], add_special_tokens=False) for k in ("chosen", "rejected")
        ]
        if not question or not all(answers) or answers[0] == answers[1]:
            raise ValueError("分词后偏好无效。")
        if (
            any(i in tokenizer.all_special_ids for a in answers for i in a)
            or tokenizer.unk_token_id in question
        ):
            raise ValueError("样本包含特殊或未知词元，请核对模型及语料。")
        if (
            len(question) + 32 > limit
            or max(map(len, answers)) + 1 + (0 if seq else len(question)) > limit
        ):
            raise ValueError("样本超过长度上限，不允许静默截断。")
        return (
            torch.tensor([question]),
            *(torch.tensor([a + [tokenizer.eos_token_id]]) for a in answers),
        )

    training, test = ([encode(pair) for pair in data[name]] for name in ("train", "test"))
    audit = [encode(pair) for pair in data.get("audit", [])]
    seen = set()
    for split in (training, test, audit):
        sequences = {
            tuple(i for i in t[0].tolist() if i not in tokenizer.all_special_ids)
            for row in split
            for t in row
        }
        if sequences & seen:
            raise ValueError("分词后的训练、留出或审计集发生重叠。")
        seen.update(sequences)

    def logp(x, y):
        if seq:
            logits = model(input_ids=x, labels=y, use_cache=False).logits
        else:
            tokens = torch.cat([x, y], dim=1)
            logits = model(input_ids=tokens[:, :-1], use_cache=False).logits[:, x.size(1) - 1 :]
        return logits.log_softmax(-1).gather(-1, y.unsqueeze(-1)).sum()

    @torch.no_grad()
    def evaluate(rows):
        scores = torch.stack([torch.stack([logp(x, y), logp(x, z)]) for x, y, z in rows])
        if not torch.isfinite(scores).all():
            raise ValueError("模型评分异常。")
        return scores

    @torch.no_grad()
    def generate(x):
        output = model.generate(
            input_ids=x,
            attention_mask=torch.ones_like(x),
            do_sample=False,
            num_beams=1,
            max_new_tokens=32,
            pad_token_id=tokenizer.eos_token_id
            if tokenizer.pad_token_id is None
            else tokenizer.pad_token_id,
        )
        answer = output[0, 1:] if seq else output[0, x.size(1) :]
        return tokenizer.decode(
            answer, skip_special_tokens=True
        ), tokenizer.eos_token_id in answer.tolist()

    def generations(rows):
        return [generate(x) for x, _, _ in rows]

    reference = evaluate(training)
    before = evaluate(test)
    previous = generations(test)
    if audit:
        audit_before = evaluate(audit)
        audit_previous = generations(audit)

    class Adapter(nn.Module):
        def __init__(self, layer):
            super().__init__()
            self.frozen = layer
            self.a = nn.Linear(layer.in_features, 4, bias=False)
            self.b = nn.Linear(4, layer.out_features, bias=False)
            nn.init.zeros_(self.b.weight)

        def forward(self, x):
            return self.frozen(x) + self.b(self.a(x))

    for name, layer in list(model.named_modules()):
        parent, _, key = name.rpartition(".")
        if key in {"q", "v", "q_proj", "v_proj"} and isinstance(layer, nn.Linear):
            setattr(model.get_submodule(parent), key, Adapter(layer))
    params = {n: p for n, p in model.named_parameters() if p.requires_grad}
    if not params:
        raise ValueError("仅支持具有独立 q、v 线性投影的模型。")
    model.eval()
    if not torch.allclose(before, evaluate(test), atol=1e-5):
        raise ValueError("适配器初值与基座不一致。")
    beta = 0.1

    def metrics(base, adapted, rows, split, legacy=False):
        ref = base[:, 0] - base[:, 1]
        scores = adapted[:, 0] - adapted[:, 1]
        extra = (
            {}
            if legacy
            else diagnostics(
                base.tolist(),
                adapted.tolist(),
                [(y.numel(), z.numel()) for _, y, z in rows],
                beta,
                data[split + "_sizes"],
            )
        )
        return {
            **extra,
            "pairs": len(ref),
            "before_wins": int((ref > 0).sum()),
            "after_wins": int((scores > 0).sum()),
            "relative_wins": int((scores > ref).sum()),
            "before_dpo_loss": math.log(2),
            "after_dpo_loss": float(-nn.functional.logsigmoid(beta * (scores - ref)).mean()),
        }

    @torch.no_grad()
    def restore(adapter):
        weights = load_file(str(adapter))
        if weights.keys() != params.keys():
            raise ValueError("权重结构不符。")
        for name, p in params.items():
            if weights[name].shape != p.shape or not torch.isfinite(weights[name]).all():
                raise ValueError("权重内容无效。")
            p.copy_(weights[name])

    def quality(split, rows, prior, post, initial, generated, independent=False):
        scores = metrics(prior, post, rows, split)
        generation = generation_metrics(data[split], initial, generated)
        return {
            split: scores,
            "generation": generation,
            "review": review_gate(scores, generation, independent=independent, synthetic=args.demo),
        }

    def build_report(adapter, epochs, legacy=False):
        report = {
            "format": "lexflow-dpo-v1" if legacy else "lexflow-dpo-v2",
            "status": "offline_only",
            "synthetic": args.demo,
            "torch": str(torch.__version__),
            "transformers": hf.__version__,
            "architecture": type(model).__name__,
            "model_sha256": original,
            "adapter_sha256": digest(adapter),
            "reload_verified": True,
            "rank": 4,
            "scale": 1,
            "beta": beta,
            "learning_rate": 0.0003,
            "seed": 11,
            "epochs": epochs,
            "trainable_parameters": sum(p.numel() for p in params.values()),
            **{k: data[k] for k in ["dataset_sha256", "train_cases", "test_cases"]},
            "train": metrics(reference, evaluate(training), training, "train", legacy),
        }
        # Bind objective settings to the adapter bytes. Legacy reports had no metadata.
        with safe_open(str(adapter), framework="pt", device="cpu") as handle:
            metadata = handle.metadata() or {}
        if metadata:
            if metadata.get("epochs") != str(epochs) or legacy:
                raise ValueError("训练参数与权重不匹配。")
            report["sft_weight"] = sft_weight(metadata["sft_weight"])
        post = evaluate(test)
        generated = generations(test)
        if legacy:
            report["test"] = metrics(before, post, test, "test", legacy=True)
        else:
            report.update(quality("test", test, before, post, previous, generated))
        if args.demo:
            report["synthetic_generation"] = {
                "prompt": data["test"][0]["prompt"],
                "before": previous[0][0],
                "after": generated[0][0],
            }
        return report, generated

    def check_inputs():
        if (
            digest(args.data) != data["dataset_sha256"]
            or original != base_digest(folder)
            or (audit and digest(args.audit) != data["audit_sha256"])
        ):
            raise ValueError("训练期间数据或模型有变更，取消保存。")

    if args.verify:
        saved = json.loads((args.verify / "report.json").read_text("utf-8"))
        adapter = args.verify / "adapter.safetensors"
        if (
            saved["format"] not in ("lexflow-dpo-v1", "lexflow-dpo-v2")
            or saved["adapter_sha256"] != digest(adapter)
            or saved["model_sha256"] != original
            or saved["dataset_sha256"] != data["dataset_sha256"]
            or saved["synthetic"] is not args.demo
            or type(saved["epochs"]) is not int
            or not 1 <= saved["epochs"] <= 10
        ):
            raise ValueError("训练材料、基座或适配器校验不符。")
        restore(adapter)
        expected, generated = build_report(
            adapter, saved["epochs"], saved["format"] == "lexflow-dpo-v1"
        )
        if saved != expected:
            raise ValueError("偏好与生成评测复核失败。")
        if audit:
            assessment = {
                "status": "offline_only",
                "audit_sha256": data["audit_sha256"],
                "audit_cases": len(data["audit_sizes"]),
                "report_sha256": digest(args.verify / "report.json"),
                "adapter_sha256": saved["adapter_sha256"],
                **quality(
                    "audit",
                    audit,
                    audit_before,
                    evaluate(audit),
                    audit_previous,
                    generations(audit),
                    True,
                ),
            }
        check_inputs()
        if audit:
            with args.audit_report.open("x", encoding="utf8", newline="\n") as f:
                json.dump(assessment, f, ensure_ascii=False, allow_nan=False, indent=2)
        if args.compare is not None:
            print(
                json.dumps(
                    {"base": previous[args.compare][0], "adapter": generated[args.compare][0]},
                    ensure_ascii=True,
                )
            )
        return

    optimizer = torch.optim.AdamW(params.values(), lr=0.0003)
    for _ in range(args.epochs):
        for row, ref in zip(training, reference[:, 0] - reference[:, 1], strict=True):
            optimizer.zero_grad(set_to_none=True)
            x, good, bad = row
            chosen = logp(x, good)
            loss = -nn.functional.logsigmoid(beta * (chosen - logp(x, bad) - ref))
            if args.sft_weight:
                loss = loss - args.sft_weight * chosen / good.numel()
            loss.backward()
            nn.utils.clip_grad_norm_(params.values(), 1.0, error_if_nonfinite=True)
            optimizer.step()
    after = evaluate(test)
    if not any(p.count_nonzero().item() for n, p in params.items() if n.endswith(".b.weight")):
        raise ValueError("权重没有更新。")
    check_inputs()
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    adapter = args.out / "adapter.safetensors"
    save_file(
        {n: p.detach() for n, p in params.items()},
        str(adapter),
        metadata={"sft_weight": str(args.sft_weight), "epochs": str(args.epochs)},
    )
    with torch.no_grad():
        for p in params.values():
            p.zero_()
    restore(adapter)
    if not torch.equal(after, evaluate(test)):
        raise ValueError("权重回读复核失败。")

    report, _ = build_report(adapter, args.epochs)
    check_inputs()
    write_json(args.out / "report.json", report)


def main():
    import tempfile

    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--data", type=Path)
    parser.add_argument(
        "--audit", type=Path, help="Independent authorized package for verification only"
    )
    parser.add_argument(
        "--audit-report",
        type=Path,
        help="New aggregate JSON file outside the model and adapter folders",
    )
    parser.add_argument("--model", type=Path, required=True)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path)
    action.add_argument("--verify", type=Path)
    parser.add_argument(
        "--compare",
        type=int,
        help="Print greedy generations for a zero-based held-out prompt during verification. Keep stdout private.",
    )
    parser.add_argument(
        "--sft-weight",
        type=sft_weight,
        default=0.0,
        help="Add weight x mean chosen-token NLL to DPO (0 to 1, training only).",
    )
    parser.add_argument("--epochs", type=int, default=1, choices=range(1, 11))
    parser.add_argument("--confirm-offline-training", action="store_true", required=True)
    args = parser.parse_args()
    if args.verify and args.sft_weight:
        parser.error("--sft-weight only applies during training")
    if bool(args.audit) != bool(args.audit_report) or (
        args.audit
        and (
            not args.verify
            or args.audit_report.exists()
            or any(
                args.audit_report.resolve().is_relative_to(d.resolve())
                for d in (args.verify, args.model)
            )
        )
    ):
        parser.error("--audit and --audit-report need --verify and a new external report path")
    if args.out and (args.out.exists() or args.out.resolve().is_relative_to(args.model.resolve())):
        parser.error("请使用模型目录之外、尚不存在的输出目录。")
    with tempfile.TemporaryDirectory() as tmp:
        if args.demo:
            args.data = Path(tmp) / "demo.json"
            write_json(args.data, synthetic_package())
        data = load_package(args.data, args.audit)
        if args.compare is not None and (
            not args.verify or not 0 <= args.compare < len(data["test"])
        ):
            parser.error("--compare needs --verify and a valid held-out index")
        train(args, data)
        if args.verify:
            print(
                "Verified base, dataset, adapter, scores and applicable synthetic generation offline."
            )
            return
        if args.demo:
            write_json(args.out / "demo.json", synthetic_package())
    print("Offline DPO completed. Review report.json. No model was deployed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(
            f"Offline DPO stopped ({type(exc).__name__}). Check data, permissions, local model and dependencies.",
            file=sys.stderr,
        )
        sys.exit(1)
