from __future__ import annotations

from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Jurisdiction = Literal["CN_MAINLAND"]
DocumentType = Literal["LAW", "ADMINISTRATIVE_REGULATION", "JUDICIAL_INTERPRETATION", "LOCAL_REGULATION"]
SourceStatus = Literal["effective", "amended", "repealed", "not_yet_effective", "unknown"]
ValidationStatus = Literal["VALID", "VALID_WITH_WARNING", "INVALID", "UNKNOWN"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LegalSearchRequest(StrictModel):
    jurisdiction: Jurisdiction = "CN_MAINLAND"
    case_type: str = Field(min_length=1, max_length=120)
    issue_title: str = Field(min_length=1, max_length=255)
    abstract_facts: list[str] = Field(min_length=1, max_length=20)
    legal_relationships: list[str] = Field(default_factory=list, max_length=10)
    key_dates: list[str] = Field(default_factory=list, max_length=20)
    necessary_amounts: list[str] = Field(default_factory=list, max_length=10)
    confirmed_terms: list[str] = Field(default_factory=list, max_length=12)
    document_types: list[DocumentType] = Field(default_factory=lambda: ["LAW", "JUDICIAL_INTERPRETATION"], min_length=1, max_length=4)
    effective_at: Optional[date] = None
    max_results: int = Field(default=20, ge=1, le=50)
    timeout_seconds: float = Field(default=10.0, gt=0, le=30)

    @field_validator("abstract_facts", "legal_relationships", "key_dates", "necessary_amounts", "confirmed_terms")
    @classmethod
    def validate_short_values(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            item = " ".join(value.split()).strip()
            if not item or len(item) > 500:
                raise ValueError("query list values must contain 1 to 500 characters")
            if item not in normalized:
                normalized.append(item)
        return normalized

    @field_validator("confirmed_terms")
    @classmethod
    def validate_terms(cls, values: list[str]) -> list[str]:
        if any(len(value) > 80 for value in values):
            raise ValueError("each query term must be at most 80 characters")
        return values


class ProviderSource(StrictModel):
    provider: Literal["FAKE_MCP", "PKULAW_MCP", "VERIFIED_CATALOG"]
    provider_record_id: str = Field(min_length=1, max_length=180)
    title: str = Field(min_length=1, max_length=500)
    document_type: DocumentType
    issuing_authority: Optional[str] = Field(default=None, max_length=255)
    jurisdiction: str = Field(min_length=1, max_length=40)
    article_number: Optional[str] = Field(default=None, max_length=120)
    article_text: Optional[str] = Field(default=None, max_length=20000)
    provider_summary: Optional[str] = Field(default=None, max_length=4000)
    promulgation_date: Optional[str] = None
    effective_date: Optional[str] = None
    expiry_date: Optional[str] = None
    status: SourceStatus
    version_label: Optional[str] = Field(default=None, max_length=160)
    source_url: Optional[str] = Field(default=None, max_length=1000)
    raw_response_reference: Optional[str] = Field(default=None, max_length=500)
    content_kind: Literal["ARTICLE_TEXT", "SUMMARY_ONLY"] = "ARTICLE_TEXT"

    @model_validator(mode="after")
    def distinguish_text_from_summary(self):
        if self.content_kind == "ARTICLE_TEXT" and not (self.article_text or "").strip():
            raise ValueError("article text is required when content_kind is ARTICLE_TEXT")
        return self


class NormalizedLegalSource(StrictModel):
    provider: str
    provider_record_id: str
    title: str
    document_type: str
    issuing_authority: Optional[str] = None
    jurisdiction: str
    article_number: Optional[str] = None
    article_text: Optional[str] = None
    provider_summary: Optional[str] = None
    promulgation_date: Optional[date] = None
    effective_date: Optional[date] = None
    expiry_date: Optional[date] = None
    status: SourceStatus
    version_label: Optional[str] = None
    source_url: Optional[str] = None
    retrieved_at: datetime
    source_identity_hash: str
    content_hash: str
    raw_response_reference: Optional[str] = None
    content_kind: Literal["ARTICLE_TEXT", "SUMMARY_ONLY"]


class SourceValidation(StrictModel):
    status: ValidationStatus
    messages: list[str] = Field(default_factory=list)
    validated_at: datetime


class LegalCitationContext(StrictModel):
    citation_id: int
    query_id: int
    source_record_id: int
    support_slot_id: Optional[int] = None
    support_slot_title: Optional[str] = None
    title: str
    article_number: Optional[str] = None
    article_text: str
    version_label: Optional[str] = None
    source_status: str
    validation_status: str
    validation_messages: list[str] = Field(default_factory=list)
    provider: str
    content_hash: str
