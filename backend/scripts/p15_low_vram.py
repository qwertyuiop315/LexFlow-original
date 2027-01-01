"""Optional small-VRAM runtime for p15_model. Preserve the frozen generator and BF16 weights."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p15_model


def main():
    import torch

    generate = p15_model.p13_experiment.answers
    count = 0
    start = time.monotonic()

    def run(model, tokenizer, questions):
        nonlocal count
        if count == 0:
            original = model.get_input_embeddings()
            if original.weight.data_ptr() == model.get_output_embeddings().weight.data_ptr():
                raise ValueError("需要输入、输出权重独立的模型。")
            table = original.to("cpu")

            class HostLookup(torch.nn.Module):
                def forward(self, ids):
                    return table(ids.cpu()).to(ids.device)

            model.set_input_embeddings(HostLookup())
            if model.device.type != "cuda":
                raise ValueError("生成设备不匹配。")
        torch.cuda.empty_cache()
        result = generate(model, tokenizer, questions)
        count += len(result)
        print(
            count,
            round(time.monotonic() - start, 1),
            torch.cuda.max_memory_allocated() // 1048576,
            flush=True,
        )
        return result

    p15_model.p13_experiment.answers = run
    try:
        p15_model.main()
    finally:
        p15_model.p13_experiment.answers = generate


if __name__ == "__main__":
    main()
