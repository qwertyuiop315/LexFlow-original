from io import BytesIO

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter
from starlette.datastructures import Headers

from app.agents.document_parser import parse_document
from app.services.document_files import prepare_upload
from app.services.local_ocr import MAX_PDF_PAGES, MODEL_DIR, LocalOCR
from app.services.local_vision import VisionError
from tests.assets import OCR_WEIGHTS, needs_weights


def test_image_upload_rejects_disguised_binary():
    upload = UploadFile(
        filename="evidence.png",
        file=BytesIO(b"not a png"),
        headers=Headers({"content-type": "image/png"}),
    )
    with pytest.raises(HTTPException) as caught:
        prepare_upload(upload)
    assert caught.value.status_code == 400


def test_pdf_page_limit_prevents_partial_result(tmp_path):
    with pytest.raises(VisionError) as caught:
        LocalOCR().pdf(tmp_path / "missing.pdf", [""] * (MAX_PDF_PAGES + 1))
    assert caught.value.status == 422


def test_integrity_failure_does_not_run_model(monkeypatch):
    monkeypatch.setenv("LEXFLOW_LOCAL_OCR", "true")
    engine = LocalOCR()
    engine.manifest = {"models": [{"file": "missing.onnx", "sha256": "0" * 64}]}
    with pytest.raises(VisionError, match="校验失败"):
        engine._load()
    assert engine.engine is None


def test_disabled_ocr_preserves_native_document_parsing(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_LOCAL_OCR", "false")
    path = tmp_path / "facts.txt"
    path.write_text("劳动合同月工资8000元", encoding="utf-8")
    result = parse_document(path)
    assert result["raw_text"] == "劳动合同月工资8000元"
    assert result["parsed_json"]["extraction_method"] == "native"
    assert result["parsed_json"]["requires_review"] is False


@pytest.fixture
def printed_image(tmp_path):
    image = Image.new("RGB", (1000, 420), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=36)
    draw.text((50, 70), "INVOICE 2026", font=font, fill="black")
    draw.text((50, 160), "Amount: 8000", font=font, fill="black")
    path = tmp_path / "invoice.png"
    image.save(path)
    return path


def test_real_ocr_image_and_scanned_pdf(printed_image, monkeypatch):
    pytest.importorskip("rapidocr_onnxruntime")
    if not (MODEL_DIR / "ch_PP-OCRv4_rec_infer.onnx").is_file():
        pytest.skip("offline weights not installed")
    monkeypatch.setenv("LEXFLOW_LOCAL_OCR", "true")
    result = parse_document(printed_image)
    assert "8000" in result["raw_text"]
    assert result["parsed_json"]["requires_review"] is True
    assert all(
        0 <= p <= 1
        for line in result["parsed_json"]["pages"][0]["lines"]
        for point in line["box"]
        for p in point
    )
    with Image.open(printed_image) as image:
        image.save(printed_image.with_suffix(".pdf"), resolution=150)
    scanned = parse_document(printed_image.with_suffix(".pdf"))
    assert "8000" in scanned["raw_text"]
    assert scanned["parsed_json"]["pages"][0]["page"] == 1
    assert scanned["parsed_json"]["pages"][0]["method"] == "ocr"


@needs_weights(*OCR_WEIGHTS)
def test_blank_scan_fails_without_fabricated_text(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXFLOW_LOCAL_OCR", "true")
    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=400, height=500)
    writer.write(path)
    with pytest.raises(ValueError, match="未提取到有效文本"):
        parse_document(path)


@needs_weights(*OCR_WEIGHTS)
def test_ocr_api_runs_real_model_and_checks_origin(printed_image, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api.local_ocr import router

    monkeypatch.setenv("LEXFLOW_LOCAL_VISION", "true")
    monkeypatch.setenv("LEXFLOW_LOCAL_OCR", "true")
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        files = {"file": ("invoice.png", printed_image.read_bytes(), "image/png")}
        response = client.post("/vision/ocr/recognize", files=files)
        assert response.status_code == 200
        assert "8000" in response.json()["raw_text"]
        assert len(response.json()["source_sha256"]) == 64
        assert (
            client.post(
                "/vision/ocr/recognize", files=files, headers={"Origin": "https://invalid.example"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/vision/ocr/recognize",
                files={"file": ("broken.pdf", b"%PDF-broken", "application/pdf")},
            ).status_code
            == 422
        )
        monkeypatch.setenv("MAX_UPLOAD_SIZE_BYTES", "100")
        assert client.post("/vision/ocr/recognize", files=files).status_code == 413
