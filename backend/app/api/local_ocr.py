from pathlib import Path
import tempfile

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool
from pypdf.errors import PdfReadError

from .local_vision import require_local
from ..services.document_files import prepare_upload
from ..services.local_ocr import local_ocr
from ..services.local_vision import VisionError

router = APIRouter(prefix="/vision/ocr", tags=["local-ocr"], dependencies=[Depends(require_local)])


@router.get("/status")
def status():
    return local_ocr.status()


def recognize_upload(file: UploadFile):
    prepared = prepare_upload(file)
    try:
        with tempfile.TemporaryDirectory(prefix="lexflow-ocr-") as directory:
            path = Path(directory) / prepared.safe_filename
            with path.open("wb") as target:
                while chunk := prepared.stream.read(1024 * 1024):
                    target.write(chunk)
            result = local_ocr.recognize(path)
            result["parsed_json"]["file_name"] = prepared.original_filename
            return result
    except VisionError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    except (ValueError, OSError, PdfReadError) as exc:
        raise HTTPException(422, f"文字识别失败：{exc}") from exc
    finally:
        prepared.close()


@router.post("/recognize")
async def recognize(file: UploadFile = File(...)):
    return await run_in_threadpool(recognize_upload, file)
