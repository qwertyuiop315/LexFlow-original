"""CPU-only inference. No network, external code loaders or project execution."""

import hashlib
import importlib
import json
import os
import re
import sys
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVICES = HERE if (HERE / "software_worker.py").exists() else HERE.parent
TOOLS = SERVICES.parents[2] / ".local-tools" if SERVICES != HERE else HERE
sys.path.insert(0, str(SERVICES))
sys.path.append(str(TOOLS / "software-parsers"))
from software_worker import GRAMMARS, LANGUAGES, sources, walk

MODEL = "jinaai/jina-embeddings-v2-base-code"
REV = "516f4baf13dec4ddddda8631e019b5737c8bc250"
HASHES = {
    "model_quantized.onnx": "ed45870251c9f0cf656e78aab0d37a23489066df8a222bb1c8caf8a45f2cb16d",
    "tokenizer.json": "b01c78a902aa4facb2f47f95449f48e2f7bbfea5d2472ee2f6ce92323c6f86e5",
}
LIMIT = 48


def collect(name, blob, expanded=False):
    from tree_sitter import Language, Parser

    chunks = {}
    skipped = 0
    count = 0
    for path, data in sources(name, blob):
        suffix = Path(path).suffix.lower()
        grammar = GRAMMARS[LANGUAGES[suffix]]
        try:
            module = importlib.import_module("tree_sitter_" + grammar)
            getter = (
                "language_tsx"
                if suffix == ".tsx"
                else "language_typescript"
                if grammar == "typescript"
                else "language"
            )
            data = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").encode()
            root = Parser(Language(getattr(module, getter)())).parse(data).root_node
        except ImportError as exc:
            if SERVICES == HERE:
                raise ValueError("缺少语法解析器 tree_sitter_" + grammar) from exc
            skipped += 1
            continue
        except (ValueError, AttributeError, TypeError):
            skipped += 1
            continue
        if root.has_error:
            skipped += 1
            continue
        lines = [m.start() for m in re.finditer(b"\n", data)]
        for fn in walk(root):
            if fn.type not in (
                "function_definition",
                "function_item",
                "function_declaration",
                "method_declaration",
                "method_definition",
                "constructor_declaration",
                "arrow_function",
                "function_expression",
            ):
                continue
            body = fn.child_by_field_name("body")
            if body is None or body.end_byte - body.start_byte < 8:
                continue
            count += 1
            if not expanded and count > LIMIT:
                continue
            if expanded and count > 8192:
                raise ValueError("expanded semantic index budget exceeded")
            key = hashlib.sha256(body.text).hexdigest()
            chunks.setdefault(
                key,
                (
                    [path, 1 + bisect_left(lines, fn.start_byte)],
                    fn.text[:16384].decode("utf8", "ignore"),
                    len(fn.text) > 16384,
                ),
            )
    if expanded:
        return chunks, {
            "found": count,
            "skipped": skipped,
            "capped": False,
            "unique": len(chunks),
            "budget": 96,
        }
    return chunks, {"found": count, "skipped": skipped, "capped": count > LIMIT}


def infer(snapshots, models, expanded=False):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    for name, digest in HASHES.items():
        if hashlib.sha256((models / name).read_bytes()).hexdigest() != digest:
            raise ValueError("model integrity")
    tok = Tokenizer.from_file(str(models / "tokenizer.json"))
    tok.enable_truncation(max_length=192)
    sessions = ort.SessionOptions()
    sessions.intra_op_num_threads = 2
    sessions.inter_op_num_threads = 1
    model = ort.InferenceSession(
        str(models / "model_quantized.onnx"), sessions, providers=["CPUExecutionProvider"]
    )
    groups, coverage = zip(
        *(collect(*snapshot, expanded=expanded) for snapshot in snapshots), strict=False
    )
    baseline = set(groups[2]) if len(groups) == 3 else set()
    vectors = []
    for items, info in zip(groups[:2], coverage, strict=False):
        info.update(excluded=len(set(items) & baseline), truncated=0)
        side = []
        if expanded:
            # Stable, order-independent sampling after upstream filtering. Reserve space for both
            # byte-identical and distinct bodies so duplicates cannot exhaust the model budget.
            other = groups[1 - len(vectors)]
            common = sorted((items.keys() & other.keys()) - baseline)
            distinct = sorted(items.keys() - other.keys() - baseline)
            budget = info["budget"]
            n = min(len(common), max(budget // 4, budget - len(distinct)))
            info["capped"] = len(common) + len(distinct) > budget
            items = {k: items[k] for k in common[:n] + distinct[: budget - n]}
        for key, (location, text, cut) in items.items():
            if key in baseline:
                continue
            enc = tok.encode(text)
            info["truncated"] += int(cut or bool(enc.overflowing))
            inputs = {
                name: np.array([values], dtype=np.int64)
                for name, values in [("input_ids", enc.ids), ("attention_mask", enc.attention_mask)]
            }
            pooled = model.run(None, inputs)[0][0].mean(axis=0, dtype=np.float64)
            norm = np.linalg.norm(pooled)
            if not np.isfinite(norm) or norm == 0:
                raise ValueError("invalid model output")
            side.append((location, pooled / norm))
        info["encoded"] = len(side)
        vectors.append(side)
    ranked = sorted(
        (
            (-round(float(a @ b), 6), left, right)
            for left, a in vectors[0]
            for right, b in vectors[1]
        )
    )
    pairs = []
    used_a, used_b = set(), set()
    for neg, left, right in ranked:
        if tuple(left) in used_a or tuple(right) in used_b:
            continue
        used_a.add(tuple(left))
        used_b.add(tuple(right))
        pairs.append(
            {
                "left": left,
                "right": right,
                "score": -neg,
                "kind": "语义候选",
                "fingerprint": "semantic-" + str(len(pairs) + 1),
            }
        )
        if len(pairs) == 8:
            break
    return {
        "model": MODEL,
        "revision": REV,
        "hashes": HASHES,
        "version": "code-v2" if expanded else "code-v1",
        "coverage": list(coverage),
        "pairs": pairs,
        "limit": "余弦值仅用于排列函数候选。名称、注释和截断可能影响排名，不能证明功能等价、同源或侵权。",
    }


if __name__ == "__main__":
    snapshots = [(name, Path(path).read_bytes()) for name, path in json.load(sys.stdin)]
    print(
        json.dumps(
            infer(
                snapshots,
                Path(os.environ.get("LEXFLOW_CODE_MODEL", TOOLS / "software-model")),
                expanded=os.environ.get("LEXFLOW_EXPANDED") == "1",
            ),
            ensure_ascii=True,
        )
    )
