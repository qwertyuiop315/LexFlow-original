"""Offline PP-OCR text detection, orientation classification and recognition."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path

from .local_vision import VisionError

MODEL_DIR = Path(__file__).resolve().parents[2] / "models" / "ocr"
MAX_PIXELS = 48_000_000
MAX_PDF_PAGES = 50


def enabled() -> bool:
    return os.getenv("LEXFLOW_LOCAL_OCR", "false").lower() == "true"


class LocalOCR:
    def __init__(self):
        self.lock = threading.Lock()
        self.engine = None
        self.manifest = None

    def _manifest(self):
        if self.manifest is None:
            self.manifest = json.loads((MODEL_DIR / "manifest.json").read_text(encoding="utf-8"))
        return self.manifest

    def status(self):
        manifest = self._manifest()
        return {
            "enabled": enabled(),
            "ready": self.engine is not None,
            "execution": "local_onnx_cpu",
            "model": manifest["name"],
            "models": [
                {**m, "installed": (MODEL_DIR / m["file"]).is_file()} for m in manifest["models"]
            ],
            "max_pdf_pages": MAX_PDF_PAGES,
            "max_pixels": MAX_PIXELS,
            "languages": ["zh", "en"],
            "requires_review": True,
        }

    def _load(self):
        if not enabled():
            raise VisionError("本地文字识别未启用，请使用 Windows 本地启动脚本。", 503)
        if self.engine is not None:
            return self.engine
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as exc:
            raise VisionError("文字识别依赖未安装，请安装 requirements-ocr.txt。", 503) from exc
        for model in self._manifest()["models"]:
            path = MODEL_DIR / model["file"]
            if (
                not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != model["sha256"]
            ):
                raise VisionError(f"OCR 模型缺失或校验失败：{model['file']}", 503)
        self.engine = RapidOCR(
            det_model_path=str(MODEL_DIR / "ch_PP-OCRv4_det_infer.onnx"),
            cls_model_path=str(MODEL_DIR / "ch_ppocr_mobile_v2.0_cls_infer.onnx"),
            rec_model_path=str(MODEL_DIR / "ch_PP-OCRv4_rec_infer.onnx"),
            intra_op_num_threads=2,
            inter_op_num_threads=1,
            det_limit_type="max",
            det_limit_side_len=1600,
            text_score=0.5,
        )
        return self.engine

    def _image(self, image, number: int):
        import numpy as np
        from PIL import ImageOps

        if image.width * image.height > MAX_PIXELS or min(image.size) < 16:
            raise VisionError("图片须至少 16×16 像素，且不超过 4800 万像素。", 422)
        image = ImageOps.exif_transpose(image).convert("RGB")
        width, height = image.size
        # RapidOCR ndarray input follows OpenCV's BGR convention.
        pixels = np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
        rows, _ = self._load()(pixels)
        lines = [
            {
                "text": str(text),
                "confidence": round(float(score), 6),
                "box": [[round(float(x) / width, 6), round(float(y) / height, 6)] for x, y in box],
            }
            for box, text, score in (rows or [])
        ]
        return {
            "page": number,
            "method": "ocr",
            "width": width,
            "height": height,
            "text": "\n".join(line["text"] for line in lines),
            "lines": lines,
        }

    def image(self, path: Path):
        from PIL import Image, UnidentifiedImageError

        with self.lock:
            try:
                with Image.open(path) as image:
                    if image.format not in {"JPEG", "PNG", "WEBP"}:
                        raise VisionError("仅支持 JPEG、PNG、WebP 图片。", 422)
                    return self._image(image, 1)
            except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
                raise VisionError("图片内容无效或无法解码。", 422) from exc

    def pdf(self, path: Path, native_pages: list[str]):
        try:
            import pypdfium2 as pdfium
        except ImportError as exc:
            raise VisionError("扫描 PDF 解析依赖未安装。", 503) from exc
        if len(native_pages) > MAX_PDF_PAGES:
            raise VisionError(f"含扫描页的 PDF 最多 {MAX_PDF_PAGES} 页，请拆分文件后上传。", 422)
        pages = []
        with self.lock:
            try:
                document = pdfium.PdfDocument(str(path))
            except pdfium.PdfiumError as exc:
                raise VisionError("扫描 PDF 无法解码，请检查文件是否损坏或加密。", 422) from exc
            try:
                for index, text in enumerate(native_pages):
                    if text.strip():
                        pages.append(
                            {"page": index + 1, "method": "native", "text": text, "lines": []}
                        )
                        continue
                    page = document[index]
                    try:
                        width, height = page.get_size()
                        if not (width > 0 and height > 0):
                            raise VisionError("PDF 页面尺寸无效。", 422)
                        bitmap = page.render(scale=min(200 / 72, 2000 / max(width, height)))
                        try:
                            with bitmap.to_pil() as image:
                                pages.append(self._image(image, index + 1))
                        finally:
                            bitmap.close()
                    finally:
                        page.close()
            finally:
                document.close()
        return pages

    def recognize(self, path: Path):
        from ..agents.document_parser import parse_document

        started = time.perf_counter()
        result = parse_document(path)
        return {
            **result,
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "processing_ms": round((time.perf_counter() - started) * 1000, 2),
        }


local_ocr = LocalOCR()
