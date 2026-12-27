"""测试要用到的大文件：部分模型权重和第三方样例不随仓库分发。

缺少时跳过并写明缺了什么、怎样补上，不让「没下载素材」看起来像「代码有错」。
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
PUBLIC = REPOSITORY / "frontend" / "public"
MODELS = REPOSITORY / "backend" / "models"

VOICE_SAMPLE = "open-source-forensics/multimodal-detector/DF_E_2000027.flac"
ROCKET_VIDEO = "open-source-forensics/videohash/rocket.webm"
MIRRORED_VIDEO = "open-source-forensics/derived/rights-mirror-crop.webm"
DRAMA_VIDEO = "sample-videos/github-drama-screen-record.webm"
PORTRAIT = "aigc-benchmarks/hidf-c01276_c01230.jpg"

OCR_WEIGHTS = (
    "ocr/ch_PP-OCRv4_det_infer.onnx",
    "ocr/ch_ppocr_mobile_v2.0_cls_infer.onnx",
    "ocr/ch_PP-OCRv4_rec_infer.onnx",
)
AIGC_WEIGHTS = ("aigc/siglip/model.onnx", "aigc/community/model.onnx")
VOICE_WEIGHTS = ("audio/aasist.onnx",)
VISION_WEIGHTS = ("vision/yolox_nano.onnx", "vision/face_detection_yunet_2023mar.onnx")


def needs_media(*names: str) -> pytest.MarkDecorator:
    missing = [name for name in names if not (PUBLIC / name).is_file()]
    return pytest.mark.skipif(
        bool(missing), reason=f"缺少第三方样例（在发布资源包中）：{', '.join(missing)}"
    )


def needs_weights(*names: str) -> pytest.MarkDecorator:
    missing = [name for name in names if not (MODELS / name).is_file()]
    hint = "python scripts/install_ocr_models.py" if names == OCR_WEIGHTS else "发布资源包"
    return pytest.mark.skipif(
        bool(missing), reason=f"缺少模型权重（来自 {hint}）：{', '.join(missing)}"
    )
