"""Optional CLI integration check with a temporary random causal model. No model download."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import torch
from offline_dpo import synthetic_package, write_json
from tokenizers import Tokenizer, models, pre_tokenizers
from transformers import LlamaConfig, LlamaForCausalLM, PreTrainedTokenizerFast


def check(folder):
    base = folder / "base"
    out = folder / "trained"
    data = folder / "pairs.json"
    package = synthetic_package()
    write_json(data, package)
    splitter = pre_tokenizers.Whitespace()
    vocab = {"[UNK]": 0, "[BOS]": 1, "[EOS]": 2}
    for case in package["cases"]:
        for text in case["pairs"][0].values():
            for token, _ in splitter.pre_tokenize_str(text):
                vocab.setdefault(token, len(vocab))
    tokenizer = Tokenizer(models.WordLevel(vocab, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = splitter
    PreTrainedTokenizerFast(
        tokenizer_object=tokenizer, unk_token="[UNK]", bos_token="[BOS]", eos_token="[EOS]"
    ).save_pretrained(base)
    torch.manual_seed(21)
    model = LlamaForCausalLM(
        LlamaConfig(
            vocab_size=len(vocab),
            hidden_size=32,
            intermediate_size=48,
            num_hidden_layers=1,
            num_attention_heads=2,
            max_position_embeddings=64,
        )
    )
    model.save_pretrained(base, safe_serialization=True)
    command = [
        sys.executable,
        str(Path(__file__).with_name("offline_dpo.py")),
        "--model",
        str(base),
        "--confirm-offline-training",
        "--data",
        str(data),
    ]
    subprocess.run([*command, "--out", str(out)], check=True)
    report = json.loads((out / "report.json").read_text("utf8"))
    assert (
        report["reload_verified"]
        and not report["synthetic"]
        and report["trainable_parameters"] == 512
    )
    assert "synthetic_generation" not in report and not (out / "demo.json").exists()
    assert report["generation"]["pairs"] == 2 and report["review"]["status"] == "blocked"
    assert not any(
        v in json.dumps(report) for c in package["cases"] for p in c["pairs"] for v in p.values()
    )
    assert report["train"]["after_dpo_loss"] < report["train"]["before_dpo_loss"]
    subprocess.run([*command, "--verify", str(out), "--compare", "0"], check=True)
    report["review"]["status"] = "manual_review_only"
    write_json(out / "report.json", report)
    result = subprocess.run([*command, "--verify", str(out)], capture_output=True)
    assert result.returncode == 1 and b"ValueError" in result.stderr
    report["review"]["status"] = "blocked"
    report["adapter_sha256"] = "0" * 64
    write_json(out / "report.json", report)
    result = subprocess.run([*command, "--verify", str(out)], capture_output=True)
    assert result.returncode == 1 and b"ValueError" in result.stderr
    print(
        "Causal training, independent comparison and rejection of changed review results and adapter digest passed."
    )


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
