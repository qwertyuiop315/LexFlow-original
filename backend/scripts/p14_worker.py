"""One local NLI triple via stdin. No case database or evaluation keys."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p12, p14_nli

if __name__ == "__main__":
    import torch

    torch.set_num_threads(4)
    model, head, pin = sys.argv[1:]
    folder = Path(model)
    triple = json.loads(sys.stdin.buffer.read(32769))
    predict = p14_nli.classifier(
        p14_nli.encoder(folder), p12.read_json(head), p12.base_digest(folder), pin
    )
    sys.stdout.buffer.write(json.dumps(predict([triple])[0]).encode())
