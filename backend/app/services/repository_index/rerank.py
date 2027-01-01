"""Optional local cosine scores for existing candidates only.

Use the same pinned tokenizer, checksums, CPU settings, truncation and L2
normalization as software_p2.semantic. Its one-to-one pair selection would
drop all but a single hit for one query; here every supplied candidate keeps
its original position instead.
"""

import json
import math
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

BYTE_LIMIT = 16384
TOKEN_LIMIT = 192
MAX_CANDIDATES = 10
TIMEOUT = 45
UNAVAILABLE = "本地代码模型不可用，请核对模型、摘要和推理依赖。原候选顺序不变。"


def _text(raw):
    # A UTF-8 BOM and CRLF can consume at most 2 bytes per output byte + BOM.
    chunk = raw[: 2 * BYTE_LIMIT + 8]
    data = chunk.removeprefix(b"\xef\xbb\xbf").replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    return data[:BYTE_LIMIT].decode("utf-8", "ignore"), len(data) > BYTE_LIMIT


def _infer(chunks):
    # Run only in the child: importing the P2 adapter modifies its Python path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
    from app.services.software_p2 import semantic

    folder = Path(os.environ.get("LEXFLOW_CODE_MODEL", semantic.TOOLS / "software-model"))
    for name, digest in semantic.HASHES.items():
        with (folder / name).open("rb") as stream:
            checksum = sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
        if checksum.hexdigest() != digest:
            raise ValueError("model integrity")

    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=TOKEN_LIMIT)
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    session = ort.InferenceSession(
        str(folder / "model_quantized.onnx"), options, providers=["CPUExecutionProvider"]
    )
    vectors = []
    truncated = 0
    for text, cut in chunks:
        encoding = tokenizer.encode(text)
        truncated += int(cut or bool(encoding.overflowing))
        inputs = {
            "input_ids": np.array([encoding.ids], dtype=np.int64),
            "attention_mask": np.array([encoding.attention_mask], dtype=np.int64),
        }
        output = session.run(None, inputs)[0][0].mean(axis=0, dtype=np.float64)
        norm = np.linalg.norm(output)
        if not np.isfinite(norm) or norm == 0:
            raise ValueError("invalid model output")
        vectors.append(output / norm)
    return {
        "scores": [round(float(vectors[0] @ candidate), 6) for candidate in vectors[1:]],
        "model": semantic.MODEL,
        "revision": semantic.REV,
        "truncated": truncated,
    }


def rank(query: bytes, candidates: list[bytes]) -> dict:
    """Return aligned scores; truncation counts query and candidates individually."""
    if not 1 <= len(candidates) <= MAX_CANDIDATES:
        raise ValueError("语义重排每次需要 1 至 10 个候选函数。")
    chunks = [_text(raw) for raw in [query, *candidates]]
    if any(not text.strip() for text, _ in chunks):
        raise ValueError("查询或候选缺少可编码的函数正文。")
    env = {
        key: os.environ[key]
        for key in ("PATH", "SystemRoot", "WINDIR", "TEMP", "TMP", "LEXFLOW_CODE_MODEL")
        if key in os.environ
    }
    env.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", TOKENIZERS_PARALLELISM="false")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", str(Path(__file__).resolve())],
            input=json.dumps(chunks, ensure_ascii=True).encode(),
            capture_output=True,
            env=env,
            check=True,
            timeout=TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result = json.loads(proc.stdout)
        scores = result["scores"]
        if len(scores) != len(candidates) or any(
            not math.isfinite(score) or abs(score) > 1 for score in scores
        ):
            raise ValueError
        return result
    except subprocess.TimeoutExpired:
        raise ValueError("本地语义重排超时，原候选顺序不变。") from None
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        raise ValueError(UNAVAILABLE) from None


if __name__ == "__main__":
    print(json.dumps(_infer(json.load(sys.stdin.buffer)), allow_nan=False))
