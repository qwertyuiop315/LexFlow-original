"""案件材料接口：上传与归档、列出、下载和删除原件。"""

from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from .. import schemas
from ..database import get_db
from ..presenters import serialize_document
from ..services import document_intake, documents
from ..services.lookup import require_case, require_document
from .deps import IdempotencyKey

router = APIRouter()

DOWNLOAD_URL_SECONDS = 300
DOWNLOAD_CHUNK_BYTES = 1024 * 1024


@router.post("/cases/{case_id}/documents/upload", response_model=schemas.DocumentOut)
def upload_document(
    case_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    operation_id: IdempotencyKey = None,
    reviewed_text: Annotated[str | None, Form(max_length=500000)] = None,
    source_sha256: Annotated[str | None, Form(pattern=r"^[a-f0-9]{64}$")] = None,
):
    require_case(db, case_id)
    document = document_intake.archive_upload(
        db,
        case_id,
        file,
        operation_id=operation_id,
        reviewed_text=reviewed_text,
        source_sha256=source_sha256,
    )
    return serialize_document(document)


@router.get("/cases/{case_id}/documents", response_model=list[schemas.DocumentOut])
def list_documents(case_id: int, db: Session = Depends(get_db)):
    require_case(db, case_id)
    return [serialize_document(item) for item in documents.list_documents(db, case_id)]


@router.get("/documents/{document_id}/download-url")
def get_document_download_url(
    document_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    document = require_document(db, document_id)
    url = documents.presigned_download_url(document, expires_in=DOWNLOAD_URL_SECONDS)
    if not url:
        url = str(request.url_for("download_document", document_id=document.id))
    return {"url": url, "expires_in": DOWNLOAD_URL_SECONDS}


@router.get("/documents/{document_id}/download", name="download_document")
def download_document(document_id: int, db: Session = Depends(get_db)):
    document = require_document(db, document_id)
    stream = documents.open_original(document)
    filename = quote(document.original_filename or document.filename)

    def stream_chunks():
        try:
            while chunk := stream.read(DOWNLOAD_CHUNK_BYTES):
                yield chunk
        finally:
            stream.close()

    return StreamingResponse(
        stream_chunks(),
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/cases/{case_id}/documents/{document_id}")
def delete_document(
    case_id: int,
    document_id: int,
    db: Session = Depends(get_db),
    operation_id: IdempotencyKey = None,
):
    require_case(db, case_id)
    documents.delete_document(db, case_id, document_id, operation_id=operation_id)
    return {"ok": True}
