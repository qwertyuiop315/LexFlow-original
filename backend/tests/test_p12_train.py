import json
import os
from copy import deepcopy
from pathlib import Path

import pytest

from scripts import p12_train as trainer


class Tokenizer:
    eos_token_id = 2
    unk_token_id = 1
    model_max_length = 1024
    all_special_ids = [0, 1, 2]

    def encode(self, text, *, add_special_tokens):
        assert not add_special_tokens
        if "<|im_end|>" in text:
            return [2]
        return [3 + ord(char) % 125 for char in text]

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt):
        assert tokenize and add_generation_prompt
        assert [m["role"] for m in messages] == ["system", "user"]
        assert "材料不足" in messages[0]["content"]
        return [0, *self.encode(messages[1]["content"], add_special_tokens=False), 2, 0]


def _demo():
    path = Path(trainer.__file__).with_name("p12_demo.json")
    package = json.loads(path.read_text(encoding="utf-8"))
    assert package["synthetic"] is True
    return package["rows"]


def test_demo_split_and_ending():
    rows = _demo()
    training, dev = trainer._encode_rows(Tokenizer(), rows, 1024)
    assert (len(training), len(dev)) == (10, 2)
    assert len({row["source_id"] for row in rows}) == len(rows)
    for prompt, chosen, rejected in training + dev:
        assert prompt[-1] == 0 and chosen[-1] == rejected[-1] == 2


@pytest.mark.parametrize("field", ["prompt", "chosen", "rejected"])
def test_special_token_rejected(field):
    rows = _demo()
    rows[-1][field] += "<|im_end|>"
    with pytest.raises(ValueError, match="特殊"):
        trainer._encode_rows(Tokenizer(), rows, 1024)


def test_refuse_truncation_overlap_and_empty_preferences():
    rows = _demo()
    with pytest.raises(ValueError, match="长度"):
        trainer._encode_rows(Tokenizer(), rows, 12)
    rows[-1]["prompt"] = rows[0]["prompt"]
    with pytest.raises(ValueError, match="重复"):
        trainer._encode_rows(Tokenizer(), rows, 1024)
    rows[0]["rejected"] = rows[0]["chosen"]
    with pytest.raises(ValueError, match="相同"):
        trainer._encode_rows(Tokenizer(), rows[:1], 1024)


def test_no_unrecognized_split_or_dev_only():
    rows = _demo()
    with pytest.raises(ValueError, match="缺少训练"):
        trainer._encode_rows(Tokenizer(), rows[-1:], 1024)
    rows[0]["split"] = "audit"
    with pytest.raises(ValueError, match="仅允许"):
        trainer._encode_rows(Tokenizer(), rows, 1024)


@pytest.mark.parametrize("sft", [0.0, 1.0])
def test_tiny_qwen_round_trip_and_completion_mask(tmp_path, sft):
    torch = pytest.importorskip("torch")
    hf = pytest.importorskip("transformers")
    pytest.importorskip("safetensors")
    device = os.getenv("LEXFLOW_P12_TEST_DEVICE", "cpu")
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(12)
        config = hf.Qwen2Config(
            vocab_size=128,
            hidden_size=32,
            intermediate_size=64,
            num_hidden_layers=2,
            num_attention_heads=4,
            num_key_value_heads=2,
            max_position_embeddings=256,
        )
        model = hf.Qwen2ForCausalLM(config).to(device).eval()
        fresh = deepcopy(model)
        rows = [_demo()[0], _demo()[2], _demo()[-1]]
        tokenizer = Tokenizer()
        row = trainer._encode_rows(tokenizer, rows, 256)[0][1]
        with torch.no_grad():
            reference = trainer._pair_logp(model, row)
            for pos, answer in enumerate(row[1:]):
                joined = torch.tensor([row[0] + answer], device=device)
                labels = joined.clone()
                labels[:, : len(row[0])] = -100
                loss = model(input_ids=joined, labels=labels, use_cache=False).loss
                torch.testing.assert_close(
                    reference[pos], -loss * len(answer), rtol=1e-5, atol=1e-4
                )
        out = tmp_path / "new"
        report = trainer.train(model, tokenizer, rows, out, 1, sft)
        assert report["verified"] and report["dev_count"] == 1
        assert report["train_count"] == 2 and report["trainable_parameters"] == 896
        assert rows[0]["prompt"] not in json.dumps(report, ensure_ascii=False, allow_nan=False)
        assert not any(p.requires_grad for p in model.parameters())
        with pytest.raises(FileExistsError):
            trainer.train(fresh, tokenizer, rows, out, 1, sft)
        restored = trainer.load_adapter(fresh, out)
        after = trainer._pair_logp(model, row)
        assert not torch.equal(after, reference)
        assert torch.equal(after, trainer._pair_logp(restored, row))
        with pytest.raises(ValueError, match="原始"):
            trainer.load_adapter(restored, out)


@pytest.mark.parametrize(
    "bad",
    [
        {"chosen": "收回三册[E3]。"},
        {"chosen": "收回三册[E1][E1]。"},
        {"chosen": "材料不足[E1]"},
        {"chosen": "材料不足。"},
        {"chosen": "三册"},
        {"chosen": "[E1]收回三册"},
        {"chosen": "Three[E1]"},
        {"prompt": "材料\n[E1] 初稿\n[E1] 终稿\n问题\n几册"},
        {"prompt": "材料\n[E1] 初稿[E2] 终稿\n问题\n几册"},
        {"prompt": "材料\n[E2] 初稿\n问题\n"},
        {"prompt": "材料\n问题\n几册"},
    ],
)
def test_invalid_prompt_or_citation(bad):
    for row in _demo():
        trainer.validate_prompt_pair(row)
    with pytest.raises(ValueError):
        trainer.validate_prompt_pair({**_demo()[0], **bad})
