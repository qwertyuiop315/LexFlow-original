from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


CaseQueryStatus = Literal["draft", "confirmed", "executed", "stale", "failed", "cancelled"]
CaseQueryResultStatus = Literal["pending", "results_available", "no_results", "failed"]
CaseSelectionStatus = Literal["pending", "adopted", "rejected"]
CaseLegalTreatment = Literal[
    "supporting", "adverse", "distinguished", "neutral", "mixed", "unknown"
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CaseSearchRequest(StrictModel):
    jurisdiction: Optional[str] = Field(default=None, max_length=80)
    case_type: Optional[str] = Field(default=None, max_length=120)
    cause_of_action: Optional[str] = Field(default=None, max_length=255)
    abstract_facts: list[str] = Field(default_factory=list, max_length=20)
    legal_relationships: list[str] = Field(default_factory=list, max_length=20)
    procedural_posture: Optional[str] = Field(default=None, max_length=255)
    court_levels: list[str] = Field(default_factory=list, max_length=10)
    date_range: dict[str, str] = Field(default_factory=dict)
    legal_anchor_citation_ids: list[int] = Field(default_factory=list, max_length=20)
    base_terms: list[str] = Field(default_factory=list, max_length=20)
    ai_suggested_terms: list[str] = Field(default_factory=list, max_length=20)
    confirmed_terms: list[str] = Field(default_factory=list, max_length=20)
    max_results: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def normalize_values(self) -> "CaseSearchRequest":
        for field in (
            "abstract_facts",
            "legal_relationships",
            "court_levels",
            "base_terms",
            "ai_suggested_terms",
            "confirmed_terms",
        ):
            values = list(dict.fromkeys(" ".join(value.split()).strip() for value in getattr(self, field) if value.strip()))
            setattr(self, field, values)
        self.date_range = {str(key): str(value) for key, value in self.date_range.items()}
        return self


class ProviderCaseRecord(StrictModel):
    # Provider names are intentionally open here.  The retrieval service still
    # validates the canonical fields below, while allowing a real provider to
    # be introduced without changing the database contract again.
    provider: str = Field(min_length=1, max_length=80)
    provider_record_id: str = Field(min_length=1, max_length=180)
    case_name: Optional[str] = Field(default=None, max_length=500)
    case_number: Optional[str] = Field(default=None, max_length=180)
    court_name: Optional[str] = Field(default=None, max_length=255)
    court_level: Optional[str] = Field(default=None, max_length=80)
    jurisdiction: Optional[str] = Field(default=None, max_length=80)
    document_type: Optional[str] = Field(default=None, max_length=80)
    cause_of_action: Optional[str] = Field(default=None, max_length=255)
    procedure: Optional[str] = Field(default=None, max_length=120)
    judgment_date: Optional[str] = None
    outcome: Optional[str] = Field(default=None, max_length=255)
    facts_summary: Optional[str] = Field(default=None, max_length=4000)
    issue: Optional[str] = Field(default=None, max_length=1000)
    reasoning_excerpt: Optional[str] = Field(default=None, max_length=10000)
    source_url: Optional[str] = Field(default=None, max_length=1000)


class NormalizedCaseRecord(StrictModel):
    provider: str
    provider_record_id: str
    case_name: Optional[str] = None
    case_number: Optional[str] = None
    court_name: Optional[str] = None
    court_level: Optional[str] = None
    jurisdiction: Optional[str] = None
    document_type: Optional[str] = None
    cause_of_action: Optional[str] = None
    procedure: Optional[str] = None
    judgment_date: Optional[date] = None
    outcome: Optional[str] = None
    provider_summary: Optional[str] = None
    source_excerpt: Optional[str] = None
    content_kind: Literal["FULL_TEXT", "EXCERPT", "SUMMARY_ONLY", "UNKNOWN"] = "UNKNOWN"
    source_url: Optional[str] = None
    validation_status: Literal["VALID", "VALID_WITH_WARNING", "INVALID", "UNKNOWN"] = "UNKNOWN"
    validation_messages: list[str] = Field(default_factory=list)
    source_identity_hash: str
    content_hash: str


class CaseRetrievalInput(StrictModel):
    case_id: int
    material_version: int
    fact_version: int
    issue_version: int
    redaction_digest: str
    redaction_references: list[dict[str, Any]] = Field(default_factory=list)
    legal_research_run_id: int
    legal_research_published_version: int
    legal_research_digest: str
    request: CaseSearchRequest
