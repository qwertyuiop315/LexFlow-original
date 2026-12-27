"""Keep generated work products out of the source-fact and redaction pipeline."""

from __future__ import annotations

from sqlalchemy.orm import Session

from .. import models
from ..utils import from_json


def is_derived_document(document):
    metadata = from_json(document.parsed_json, {})
    return (
        document.processing_status == "derived"
        or metadata.get("source_type") == "verified_legal_document"
    )


def source_documents(documents):
    return [document for document in documents if not is_derived_document(document)]


def case_material_text(db: Session, case: models.Case) -> str:
    documents = db.query(models.Document).filter(models.Document.case_id == case.id).all()
    documents = source_documents(documents)
    parts = [f"[{item.filename}]\n{item.raw_text}" for item in documents if item.raw_text]
    if case.raw_facts and case.raw_facts not in "\n".join(parts):
        parts.insert(0, f"[用户原始事实]\n{case.raw_facts}")
    elif case.summary and case.summary not in "\n".join(parts):
        parts.insert(0, f"[案件登记]\n{case.summary}")
    return "\n\n".join(parts) or "尚未提供可解析的案件事实。"
