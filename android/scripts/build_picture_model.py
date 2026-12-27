"""把看画面的模型压小：Community Forensics 的 FP32 权重换成 INT8，87 MB 变成 24 MB。

只换数字的存法（动态量化），不训练，也不需要数据。矩阵乘法的权重按通道取 8 位整数，其余部分保持浮点。
原始权重公开在 huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT，版本 ac6ee457，MIT 许可，
电脑端也用它（backend/models/aigc/manifest.json 里的 community）。

用法，换个环境跑也会得到同样的指纹：
    uv run --no-project --python 3.12 --with onnxruntime==1.22.1 --with onnx==1.18.0 --with "numpy<2" \\
        python android/scripts/build_picture_model.py backend/models/aigc/community/model.onnx
"""

from __future__ import annotations

import hashlib
import sys
import tempfile
from pathlib import Path

from onnxruntime.quantization import QuantType, quantize_dynamic
from onnxruntime.quantization.shape_inference import quant_pre_process

TARGET = Path(__file__).resolve().parents[1] / "platform/models/community-forensics-int8.onnx"
SOURCE_SHA256 = "841b3187b144dfc51a59329768628903f3e715ab6ca38854ea8bf5f1d11bd0e3"
TARGET_SHA256 = "d7c1ce5e3d6cbd8294d293684b297cc11055e9f5de42218ebcec5ae3064257b8"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(source: Path) -> None:
    if digest(source) != SOURCE_SHA256:
        sys.exit("原始权重和记录的指纹对不上")
    with tempfile.TemporaryDirectory() as folder:
        prepared, small = Path(folder) / "prepared.onnx", Path(folder) / "small.onnx"
        quant_pre_process(source, prepared, skip_symbolic_shape=True)
        quantize_dynamic(prepared, small, op_types_to_quantize=["MatMul", "Gemm"], weight_type=QuantType.QInt8, per_channel=True)
        if digest(small) != TARGET_SHA256:
            sys.exit("转换结果和记录的指纹对不上，请核对 onnxruntime 和 onnx 的版本")
        TARGET.write_bytes(small.read_bytes())
    print(f"{TARGET.name}：{TARGET.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
