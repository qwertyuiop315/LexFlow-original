from pathlib import Path

from docx import Document as DocxDocument
from docx.table import Table
from pypdf import PdfReader


def _word_lines(container):
    """Keep each table with its surrounding clauses, including tables inside cells."""
    for block in container.iter_inner_content():
        if not isinstance(block, Table):
            yield block.text
            continue
        # python-docx exposes each merged cell at every covered grid position.
        # Empty continuations keep column alignment without duplicating amounts.
        seen = set()
        for row in block.rows:
            values = []
            for cell in row.cells:
                if cell._tc in seen:
                    values.append("")
                else:
                    seen.add(cell._tc)
                    values.append("\n".join(_word_lines(cell)))
            yield "\t".join(values)


def parse_document(path: Path) -> dict:
    suffix = path.suffix.lower()
    pages = []
    extraction_method = "native"
    if suffix == ".txt":
        raw_text = path.read_text(encoding="utf-8", errors="ignore")
    elif suffix == ".pdf":
        reader = PdfReader(str(path))
        native_pages = [page.extract_text() or "" for page in reader.pages]
        from ..services.local_ocr import enabled, local_ocr

        if enabled() and any(not text.strip() for text in native_pages):
            pages = local_ocr.pdf(path, native_pages)
            extraction_method = "mixed" if any(text.strip() for text in native_pages) else "ocr"
        else:
            pages = [
                {"page": i + 1, "method": "native", "text": text, "lines": []}
                for i, text in enumerate(native_pages)
            ]
        raw_text = "\n\n".join(page["text"] for page in pages)
    elif suffix == ".docx":
        doc = DocxDocument(str(path))
        raw_text = "\n".join(_word_lines(doc))
    elif suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        from ..services.local_ocr import local_ocr

        pages = [local_ocr.image(path)]
        raw_text = pages[0]["text"]
        extraction_method = "ocr"
    else:
        raw_text = path.read_text(encoding="utf-8", errors="ignore")

    if not raw_text.strip():
        raise ValueError("未提取到有效文本，请检查清晰度、页面方向或手动录入文字")

    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    parsed_json = {
        "file_name": path.name,
        "file_type": suffix.replace(".", "") or "unknown",
        "line_count": len(lines),
        "keywords": _extract_keywords(raw_text),
        "preview": raw_text[:500],
        "extraction_method": extraction_method,
        "pages": pages,
        "requires_review": extraction_method != "native",
    }
    if extraction_method != "native":
        from ..services.local_ocr import local_ocr

        parsed_json["ocr_models"] = local_ocr.status()["models"]
    return {"raw_text": raw_text, "parsed_json": parsed_json}


def _extract_keywords(text: str) -> list[str]:
    candidates = ["劳动合同", "工资", "加班", "解除", "微信", "考勤", "赔偿金", "劳动关系", "仲裁"]
    return [item for item in candidates if item in text]
