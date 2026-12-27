"""把看画面的模型压小：Community Forensics 的权重从 32 位浮点改存成 8 位整数，87 MB 变成 24 MB。

只换权重的存法，不训练，也不需要数据。矩阵的每一列各定一个刻度，装载时还原成浮点再算。
没有把运算也换成整数（动态量化）：那样快一些，但换一种处理器分数就会变，手机上可能和电脑上差出 0.18。

原始权重公开在 huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT，版本 ac6ee457，MIT 许可，
电脑端也用它（backend/models/aigc/manifest.json 里的 community）。

用法，换个环境跑也会得到同样的指纹：
    uv run --no-project --python 3.12 --with onnx==1.18.0 --with "numpy<2" \\
        python android/scripts/build_picture_model.py backend/models/aigc/community/model.onnx
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

TARGET = Path(__file__).resolve().parents[1] / "platform/models/community-forensics-int8.onnx"
SOURCE_SHA256 = "841b3187b144dfc51a59329768628903f3e715ab6ca38854ea8bf5f1d11bd0e3"
TARGET_SHA256 = "b725c024597f53ff10e8ee4a03d6cd2d8dd6ffbf928c3b811e82b898b2db75db"


def shrink(model: onnx.ModelProto) -> None:
    graph = model.graph
    weights = {tensor.name: tensor for tensor in graph.initializer if len(tensor.dims) == 2}
    restore = []
    for name in dict.fromkeys(node.input[1] for node in graph.node if node.op_type == "MatMul" and node.input[1] in weights):
        values = numpy_helper.to_array(weights[name])
        scale = np.abs(values).max(axis=0, keepdims=True) / 127
        graph.initializer.remove(weights[name])
        graph.initializer.append(numpy_helper.from_array(np.round(values / scale).astype(np.int8), f"{name}.int8"))
        graph.initializer.append(numpy_helper.from_array(scale, f"{name}.scale"))
        restore.append(helper.make_node("Cast", [f"{name}.int8"], [f"{name}.whole"], to=TensorProto.FLOAT))
        restore.append(helper.make_node("Mul", [f"{name}.whole", f"{name}.scale"], [name]))
    nodes = [*restore, *graph.node]
    del graph.node[:]
    graph.node.extend(nodes)


def main(source: Path) -> None:
    original = source.read_bytes()
    if hashlib.sha256(original).hexdigest() != SOURCE_SHA256:
        sys.exit("原始权重和记录的指纹对不上")
    model = onnx.load_from_string(original)
    shrink(model)
    small = model.SerializeToString(deterministic=True)
    if hashlib.sha256(small).hexdigest() != TARGET_SHA256:
        sys.exit("转换结果和记录的指纹对不上，请核对 onnx 和 numpy 的版本")
    TARGET.write_bytes(small)
    print(f"{TARGET.name}：{len(small) / 1e6:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
