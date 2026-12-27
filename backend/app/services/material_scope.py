"""Keep generated work products out of the source-fact and redaction pipeline."""

from ..utils import from_json


def is_derived_document(document):
    metadata = from_json(document.parsed_json, {})
    return (
        document.processing_status == "derived"
        or metadata.get("source_type") == "verified_legal_document"
    )


def source_documents(documents):
    return [document for document in documents if not is_derived_document(document)]
