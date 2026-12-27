from __future__ import annotations

import re
from collections import Counter

from .errors import LegalReasoningValidationError
from .frameworks.base import LegalFrameworkDefinition
from .frameworks.contract_breach_v1 import CONTRACT_BREACH_FRAMEWORK_V1, TEMPLATE_VERSION
from .schemas import (
    ContractReasoningCandidate,
    ReasoningFactReference,
    ReasoningValidationIssue,
    ReasoningValidationResult,
)

_GENERIC_TITLES = {
    "争议焦点",
    "法律问题",
    "合同纠纷",
    "违约责任",
    "其他问题",
    "待确认",
    "issue",
    "legal issue",
}
_STATUTORY_REFERENCE = re.compile(
    r"第[一二三四五六七八九十百千万零〇两0-9]+条|\b(?:article|art\.)\s*\d+", re.IGNORECASE
)


def _issue(code: str, path: str, message: str) -> ReasoningValidationIssue:
    return ReasoningValidationIssue(code=code, path=path, message=message)


def _duplicate_values(values: list[str]) -> set[str]:
    return {value for value, count in Counter(values).items() if count > 1}


def _has_cycle(parent_by_node: dict[str, str | None]) -> bool:
    for start in parent_by_node:
        visiting: set[str] = set()
        current: str | None = start
        while current is not None:
            if current in visiting:
                return True
            visiting.add(current)
            current = parent_by_node.get(current)
    return False


def validate_contract_reasoning(
    candidate: ContractReasoningCandidate,
    *,
    allowed_fact_ids: set[int] | frozenset[int],
    allowed_fact_references: dict[int, ReasoningFactReference] | None = None,
    framework: LegalFrameworkDefinition = CONTRACT_BREACH_FRAMEWORK_V1,
) -> ReasoningValidationResult:
    """Validate an AI/human candidate without reading the database."""

    errors: list[ReasoningValidationIssue] = []
    if candidate.framework_code != framework.code:
        errors.append(
            _issue(
                "framework_mismatch",
                "framework_code",
                "Reasoning framework is not the server-selected contract framework.",
            )
        )
    if candidate.methodology_version != framework.methodology_version:
        errors.append(
            _issue(
                "methodology_mismatch",
                "methodology_version",
                "Reasoning methodology version is not supported.",
            )
        )
    if candidate.classification.classification_code != framework.classification_code:
        errors.append(
            _issue(
                "classification_mismatch",
                "classification.classification_code",
                "Case classification is outside Contract Agent V1.",
            )
        )

    claim_keys = [claim.claim_key for claim in candidate.claims]
    for key in sorted(_duplicate_values(claim_keys)):
        errors.append(_issue("duplicate_claim_key", "claims", f"Duplicate claim key: {key}"))
    claims_by_key = {claim.claim_key: claim for claim in candidate.claims}

    element_keys_by_claim: dict[str, set[str]] = {}
    for claim_index, claim in enumerate(candidate.claims):
        claim_path = f"claims[{claim_index}]"
        definition = framework.claim_definitions.get(claim.claim_type)
        if definition is None:
            errors.append(
                _issue(
                    "unsupported_claim_type",
                    f"{claim_path}.claim_type",
                    f"Unsupported claim type: {claim.claim_type}",
                )
            )
            continue
        element_keys = [element.element_key for element in claim.elements]
        for key in sorted(_duplicate_values(element_keys)):
            errors.append(
                _issue(
                    "duplicate_element_key",
                    f"{claim_path}.elements",
                    f"Duplicate element key: {key}",
                )
            )
        actual_keys = set(element_keys)
        element_keys_by_claim[claim.claim_key] = actual_keys
        for missing_key in sorted(definition.required_element_keys - actual_keys):
            errors.append(
                _issue(
                    "missing_required_element",
                    f"{claim_path}.elements",
                    f"Required element is missing: {missing_key}",
                )
            )
        definitions_by_key = {element.key: element for element in definition.elements}
        for element_index, element in enumerate(claim.elements):
            element_path = f"{claim_path}.elements[{element_index}]"
            template = definitions_by_key.get(element.element_key)
            if template is None:
                errors.append(
                    _issue(
                        "unknown_element",
                        f"{element_path}.element_key",
                        f"Element is not part of the selected claim template: {element.element_key}",
                    )
                )
            else:
                if element.element_type != template.element_type:
                    errors.append(
                        _issue(
                            "element_type_mismatch",
                            f"{element_path}.element_type",
                            "Element type differs from the server-owned template.",
                        )
                    )
                if element.template_version != TEMPLATE_VERSION:
                    errors.append(
                        _issue(
                            "element_template_mismatch",
                            f"{element_path}.template_version",
                            "Element template version is not supported.",
                        )
                    )
                if (
                    element.name != template.name
                    or element.legal_question != template.legal_question
                ):
                    errors.append(
                        _issue(
                            "element_template_content_mismatch",
                            element_path,
                            "Element content differs from the server-owned template.",
                        )
                    )
            if element.fact_status == "missing" and element.assessment == "satisfied":
                errors.append(
                    _issue(
                        "missing_fact_marked_satisfied",
                        element_path,
                        "An element with missing facts cannot be assessed as satisfied.",
                    )
                )

    for link_index, link in enumerate(candidate.fact_links):
        path = f"fact_links[{link_index}]"
        if link.fact_id not in allowed_fact_ids:
            errors.append(
                _issue(
                    "fact_not_allowed",
                    f"{path}.fact_id",
                    "Fact reference is not in the allowed adopted fact set.",
                )
            )
        elif allowed_fact_references is not None:
            expected = allowed_fact_references.get(link.fact_id)
            if expected is None:
                errors.append(
                    _issue(
                        "fact_not_allowed",
                        f"{path}.fact_id",
                        "Fact reference is not in the allowed adopted fact set.",
                    )
                )
            elif (
                link.fact_version != expected.fact_version
                or link.fact_content_hash != expected.fact_content_hash
            ):
                errors.append(
                    _issue(
                        "fact_reference_mismatch",
                        path,
                        "Fact version or content hash differs from the adopted input snapshot.",
                    )
                )
        if link.claim_key not in claims_by_key:
            errors.append(
                _issue(
                    "unknown_claim_reference",
                    f"{path}.claim_key",
                    "Fact link references an unknown claim.",
                )
            )
        elif link.element_key not in element_keys_by_claim.get(link.claim_key, set()):
            errors.append(
                _issue(
                    "unknown_element_reference",
                    f"{path}.element_key",
                    "Fact link references an unknown element.",
                )
            )

    node_keys = [node.node_key for node in candidate.issue_nodes]
    for key in sorted(_duplicate_values(node_keys)):
        errors.append(
            _issue("duplicate_issue_node_key", "issue_nodes", f"Duplicate issue node key: {key}")
        )
    nodes_by_key = {node.node_key: node for node in candidate.issue_nodes}
    parent_by_node = {node.node_key: node.parent_node_key for node in candidate.issue_nodes}
    for node_index, node in enumerate(candidate.issue_nodes):
        path = f"issue_nodes[{node_index}]"
        if node.parent_node_key is not None and node.parent_node_key not in nodes_by_key:
            errors.append(
                _issue(
                    "unknown_parent_node",
                    f"{path}.parent_node_key",
                    "Issue node parent does not exist.",
                )
            )
        if node.claim_key not in claims_by_key:
            errors.append(
                _issue(
                    "unknown_claim_reference",
                    f"{path}.claim_key",
                    "Issue node references an unknown claim.",
                )
            )
        elif node.element_key is not None and node.element_key not in element_keys_by_claim.get(
            node.claim_key, set()
        ):
            errors.append(
                _issue(
                    "unknown_element_reference",
                    f"{path}.element_key",
                    "Issue node references an unknown element.",
                )
            )
        normalized_title = " ".join(node.title.strip().lower().split())
        if not normalized_title or normalized_title in _GENERIC_TITLES:
            errors.append(
                _issue(
                    "generic_issue_title",
                    f"{path}.title",
                    "Issue title is too generic for legal review.",
                )
            )

    if _has_cycle(parent_by_node):
        errors.append(_issue("issue_tree_cycle", "issue_nodes", "Issue tree contains a cycle."))

    text_fields: list[tuple[str, str | None]] = []
    for claim_index, claim in enumerate(candidate.claims):
        text_fields.append(
            (f"claims[{claim_index}].legal_basis_hypothesis", claim.legal_basis_hypothesis)
        )
        for element_index, element in enumerate(claim.elements):
            text_fields.extend(
                [
                    (
                        f"claims[{claim_index}].elements[{element_index}].reasoning",
                        element.reasoning,
                    ),
                    (
                        f"claims[{claim_index}].elements[{element_index}].research_question",
                        element.research_question,
                    ),
                ]
            )
    for path, value in text_fields:
        if value and _STATUTORY_REFERENCE.search(value):
            errors.append(
                _issue(
                    "unverified_statutory_reference",
                    path,
                    "Sprint 1 reasoning cannot invent or embed statutory article references.",
                )
            )

    return ReasoningValidationResult(valid=not errors, errors=errors)


def assert_valid_contract_reasoning(
    candidate: ContractReasoningCandidate,
    *,
    allowed_fact_ids: set[int] | frozenset[int],
    allowed_fact_references: dict[int, ReasoningFactReference] | None = None,
    framework: LegalFrameworkDefinition = CONTRACT_BREACH_FRAMEWORK_V1,
) -> None:
    result = validate_contract_reasoning(
        candidate,
        allowed_fact_ids=allowed_fact_ids,
        allowed_fact_references=allowed_fact_references,
        framework=framework,
    )
    if not result.valid:
        raise LegalReasoningValidationError(
            "Legal reasoning candidate failed framework validation.",
            details=[error.model_dump() for error in result.errors],
        )
