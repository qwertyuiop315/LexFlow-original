"""One request per process. Offline base only, no adapter loading or persistence."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.p12 import generate, load_base, prompt_for


def main():
    case = json.loads(sys.stdin.buffer.read(512 * 1024 + 1))
    prompt_for(case)
    import torch

    torch.set_num_threads(4)
    model, tokenizer = load_base(Path(sys.argv[1]), sys.argv[2])
    answer = generate(model, tokenizer, case)
    sys.stdout.buffer.write(json.dumps(answer).encode())


if __name__ == "__main__":
    main()
