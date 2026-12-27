import hashlib
import json
from io import BytesIO

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.api import documents as documents_api
from app.database import Base, get_db
from app.services import document_intake
from app.services.local_ocr import MODEL_DIR
from app.services.storage import LocalStorageService


@pytest.fixture
def archive_client(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    case = models.Case(title="OCR 归档测试", claimant="甲", employer="乙")
    db.add(case)
    db.commit()
    db.refresh(case)
    storage = LocalStorageService(tmp_path / "objects")
    monkeypatch.setattr(document_intake, "get_storage_service", lambda: storage)
    monkeypatch.setenv("LEXFLOW_LOCAL_OCR", "true")
    app = FastAPI()
    app.add_api_route(
        "/cases/{case_id}/documents/upload", documents_api.upload_document, methods=["POST"]
    )
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as client:
            yield client, db, case, storage
    finally:
        db.close()
        engine.dispose()


def test_review_requires_matching_original_before_persistence(archive_client, monkeypatch):
    client, db, case, storage = archive_client
    monkeypatch.setattr(
        document_intake,
        "parse_document",
        lambda *_: pytest.fail("mismatched input must not reach parsing"),
    )
    files = {"file": ("original.txt", b"original words", "text/plain")}
    for form, expected in [
        ({"reviewed_text": "corrected words"}, 422),
        ({"reviewed_text": "corrected words", "source_sha256": "0" * 64}, 409),
    ]:
        response = client.post(f"/cases/{case.id}/documents/upload", files=files, data=form)
        assert response.status_code == expected
    assert db.query(models.Document).count() == 0


def test_real_ocr_review_preserves_original_and_drives_material_text(archive_client):
    pytest.importorskip("rapidocr_onnxruntime")
    if not (MODEL_DIR / "ch_PP-OCRv4_rec_infer.onnx").is_file():
        pytest.skip("offline OCR weights not installed")
    client, db, case, storage = archive_client
    image = Image.new("RGB", (900, 300), "white")
    ImageDraw.Draw(image).text(
        (30, 60), "INVOICE Amount: 8000", font=ImageFont.load_default(size=38), fill="black"
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    original = buffer.getvalue()
    digest = hashlib.sha256(original).hexdigest()
    files = {"file": ("invoice.png", original, "image/png")}
    form = {"reviewed_text": "INVOICE Amount: 8100\nReviewed by operator", "source_sha256": digest}
    before_version = case.material_version
    response = client.post(f"/cases/{case.id}/documents/upload", files=files, data=form)
    assert response.status_code == 200, response.text
    data = response.json()
    document = db.get(models.Document, data["id"])
    review = json.loads(document.parsed_json)["ocr_review"]
    assert "8000" in review["original_recognized_text"]
    assert "8100" not in review["original_recognized_text"]
    assert review["reviewed_text"] == document.raw_text == form["reviewed_text"]
    assert review["text_modified"] and review["source_sha256"] == digest
    with storage.open_stream(document.storage_key) as stream:
        assert stream.read() == original
    db.refresh(case)
    assert case.material_version > before_version
    trace = (
        db.query(models.DecisionTrace)
        .filter_by(object_id=document.id, action="核对并归档 OCR 材料")
        .one()
    )
    assert "8000" in trace.ai_suggestion
    assert trace.human_revision == form["reviewed_text"]
    # Repeated confirmation must not create another document or overwrite review history.
    assert (
        client.post(f"/cases/{case.id}/documents/upload", files=files, data=form).status_code == 409
    )
    assert db.query(models.Document).count() == 1


def test_regular_document_upload_keeps_existing_behavior(archive_client):
    client, db, case, storage = archive_client
    response = client.post(
        f"/cases/{case.id}/documents/upload",
        files={"file": ("notes.txt", b"unchanged material", "text/plain")},
    )
    assert response.status_code == 200, response.text
    assert response.json()["raw_text"] == "unchanged material"
    assert "ocr_review" not in response.json()["parsed_json"]


def test_browser_multipart_line_endings_do_not_count_as_a_review_change(archive_client):
    client, db, case, storage = archive_client
    original = b"first line\nsecond line"
    response = client.post(
        f"/cases/{case.id}/documents/upload",
        files={"file": ("lines.txt", original, "text/plain")},
        data={
            "reviewed_text": "first line\r\nsecond line",
            "source_sha256": hashlib.sha256(original).hexdigest(),
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["raw_text"] == original.decode()
    assert data["parsed_json"]["ocr_review"]["text_modified"] is False
