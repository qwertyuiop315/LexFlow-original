"""把文字识别模型从已安装的 rapidocr-onnxruntime 包里复制到 models/ocr。

权重文件约 16 MB，不进仓库。来源包版本固定，复制前后都按 manifest.json
里的大小和 SHA-256 校验，对不上就停下，不会装上来历不明的文件。

用法：python scripts/install_ocr_models.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "ocr"


def _matches(path: Path, expected: dict[str, object]) -> bool:
    return (
        path.is_file()
        and path.stat().st_size == expected["bytes"]
        and hashlib.sha256(path.read_bytes()).hexdigest() == expected["sha256"]
    )


def install(model_dir: Path = MODEL_DIR) -> int:
    package = importlib.util.find_spec("rapidocr_onnxruntime")
    if package is None or not package.submodule_search_locations:
        print(
            "没有安装 rapidocr-onnxruntime，请先执行：pip install -r requirements-ocr.txt",
            file=sys.stderr,
        )
        return 1
    source_dir = Path(next(iter(package.submodule_search_locations))) / "models"
    manifest = json.loads((MODEL_DIR / "manifest.json").read_text(encoding="utf-8"))
    for model in manifest["models"]:
        target = model_dir / model["file"]
        if _matches(target, model):
            print(f"已就绪 {model['file']}")
            continue
        source = source_dir / model["file"]
        if not _matches(source, model):
            print(f"来源包中的 {model['file']} 缺失或校验不符", file=sys.stderr)
            return 1
        model_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        if not _matches(target, model):
            target.unlink(missing_ok=True)
            print(f"复制后的 {model['file']} 校验不符", file=sys.stderr)
            return 1
        print(f"已安装 {model['file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(install())
