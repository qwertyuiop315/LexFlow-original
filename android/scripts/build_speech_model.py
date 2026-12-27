"""把听写模型压小：权重从 32 位浮点改存成 16 位浮点，56 MB 变成 31 MB，字表也放进去。

只换权重的存法，不训练，也不需要数据，装载时还原成 32 位再算。
同一个包里现成的 8 位版只有 25 MB，但测下来会漏字，字错率高出几个百分点，见 evaluation/inspect/README.md。

原始模型是 k2-fsa 公开的中文流式模型，包里的 README 写明 Apache-2.0：
https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23.tar.bz2

用法，参数是解压出来的目录，换个环境跑也会得到同样的指纹：
    uv run --no-project --python 3.12 --with onnx==1.18.0 --with "numpy<2" \\
        python android/scripts/build_speech_model.py sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

TARGET = Path(__file__).resolve().parents[1] / "platform/models"
TOKENS_SHA256 = "8b294db9045d6e5f94647f4c1eec1af4da143a75053c399611444b378ff966ac"

# 每一份的名字，原始文件和转换结果的指纹。
PARTS = {
    "encoder": (
        "84c6a8f372686faa5b8f45f2d79f0816f76dcd9f547acb9a90eba2772d7eda8b",
        "9f37d92a2253d9c9ec0597ccef5a3d6e4dbe808ab7be231ca5fc6acaa6b91883",
    ),
    "decoder": (
        "5ee0f03a2768ff1d5c83ef3a493243c7935d316cd41280037b14783a3467cc78",
        "f9fb3325aab1b672eb0311d0bcb39606344dc078b7aa948152c3113b8a81d60e",
    ),
    "joiner": (
        "030212efaea9a8b6a4fa98faf6ac6055529c4408cf4865e898220ddd02780f34",
        "44949fb5334b48b716b3f0cb074ea3724d63e7f4d1fa4e18d50626cced078d8a",
    ),
}

# 比这还小的权重不值得换。
SMALLEST = 256


def halve(graph: onnx.GraphProto) -> None:
    restore = []
    for tensor in [t for t in graph.initializer if t.data_type == TensorProto.FLOAT and np.prod(t.dims) >= SMALLEST]:
        graph.initializer.remove(tensor)
        graph.initializer.append(numpy_helper.from_array(numpy_helper.to_array(tensor).astype(np.float16), f"{tensor.name}.half"))
        restore.append(helper.make_node("Cast", [f"{tensor.name}.half"], [tensor.name], to=TensorProto.FLOAT))
    nodes = [*restore, *graph.node]
    del graph.node[:]
    graph.node.extend(nodes)


def checked(content: bytes, sha256: str, name: str) -> bytes:
    if hashlib.sha256(content).hexdigest() != sha256:
        sys.exit(f"{name} 和记录的指纹对不上")
    return content


def main(source: Path) -> None:
    table = checked((source / "tokens.txt").read_bytes(), TOKENS_SHA256, "字表").decode()
    for part, (before, after) in PARTS.items():
        model = onnx.load_from_string(checked((source / f"{part}-epoch-99-avg-1.onnx").read_bytes(), before, f"原始的 {part}"))
        halve(model.graph)
        if part == "joiner":  # 每行一个字，行号就是它的编号
            words = [line.rsplit(" ", 1) for line in table.splitlines()]
            assert [int(number) for _, number in words] == list(range(len(words)))
            helper.set_model_props(model, {"character": "\n".join(word for word, _ in words)})
        small = checked(model.SerializeToString(deterministic=True), after, f"转换好的 {part}")
        (TARGET / f"zipformer-zh-{part}.onnx").write_bytes(small)
        print(f"zipformer-zh-{part}.onnx：{len(small) / 1e6:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
