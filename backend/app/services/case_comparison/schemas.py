from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


LegalValue = Literal["supporting", "adverse", "distinguished", "neutral"]


class ComparisonSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    similar_facts: list[str] = Field(default_factory=list)
    similar_issues: list[str] = Field(default_factory=list)
    similar_legal_relationships: list[str] = Field(default_factory=list)
    key_fact_differences: list[str] = Field(default_factory=list)
    procedural_differences: list[str] = Field(default_factory=list)
    legal_application_differences: list[str] = Field(default_factory=list)


class ComparisonRisk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    usage_risks: list[str] = Field(default_factory=list)
    applicability_limits: list[str] = Field(default_factory=list)


class CaseComparisonItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation_id: int
    source_record_id: int
    issue_id: int
    case_name: Optional[str] = None
    case_number: Optional[str] = None
    court: Optional[str] = None
    judgment_date: Optional[str] = None
    similarity: ComparisonSection
    difference: ComparisonSection
    legal_value: LegalValue
    risk: ComparisonRisk


class CaseComparisonResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    items: list[CaseComparisonItem] = Field(default_factory=list)
    disclaimer: str
    llm_meta: dict[str, Any] = Field(default_factory=dict, alias="_llm")
