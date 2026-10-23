from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel

from .frameworks.base import LegalFrameworkDefinition
from .schemas import ContractReasoningCandidate, ReasoningInputContext


def canonical_json(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def canonical_hash(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def fact_content_hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def calculate_input_hash(
    context: ReasoningInputContext,
    framework: LegalFrameworkDefinition,
) -> str:
    return canonical_hash(
        {
            "case_id": context.case_id,
            "case_type": context.case_type,
            "claims": context.claims,
            "defenses": context.defenses,
            "procedural_posture": context.procedural_posture,
            "fact_version": context.fact_version,
            "facts": [
                {
                    "id": fact.id,
                    "fact_version": fact.fact_version,
                    "content_hash": fact.content_hash,
                }
                for fact in sorted(context.facts, key=lambda item: item.id)
            ],
            "redaction_digest": context.redaction_digest,
            "framework": framework.code,
            "methodology_version": framework.methodology_version,
        }
    )


def calculate_intake_digest(context: ReasoningInputContext) -> str:
    return canonical_hash(
        {
            "case_type": context.case_type,
            "claims": context.claims,
            "defenses": context.defenses,
            "procedural_posture": context.procedural_posture,
        }
    )


def calculate_output_digest(candidate: ContractReasoningCandidate) -> str:
    return canonical_hash(
        {
            "classification": candidate.classification.model_dump(mode="json"),
            "claims": [claim.model_dump(mode="json") for claim in candidate.claims],
            "fact_links": [link.model_dump(mode="json") for link in candidate.fact_links],
            "issue_nodes": [node.model_dump(mode="json") for node in candidate.issue_nodes],
        }
    )
