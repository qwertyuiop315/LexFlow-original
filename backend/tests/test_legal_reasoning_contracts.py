from __future__ import annotations

from copy import deepcopy

from app.services.legal_reasoning.frameworks.contract_breach_v1 import (
    CONTRACT_BREACH_FRAMEWORK_V1,
    TEMPLATE_VERSION,
)
from app.services.legal_reasoning.schemas import ContractReasoningCandidate, ReasoningFactReference
from app.services.legal_reasoning.validator import validate_contract_reasoning


def valid_candidate_payload() -> dict:
    definition = CONTRACT_BREACH_FRAMEWORK_V1.claim_definitions["PAYMENT_OBLIGATION"]
    elements = [
        {
            "element_key": element.key,
            "element_type": element.element_type,
            "template_version": TEMPLATE_VERSION,
            "name": element.name,
            "legal_question": element.legal_question,
            "burden_party": element.burden_party,
            "fact_status": "supported",
            "assessment": "satisfied",
            "reasoning": "已采用事实能够支持该要件，仍需律师复核。",
            "sort_order": index,
        }
        for index, element in enumerate(definition.elements)
    ]
    return {
        "framework_code": CONTRACT_BREACH_FRAMEWORK_V1.code,
        "methodology_version": CONTRACT_BREACH_FRAMEWORK_V1.methodology_version,
        "classification": {
            "classification_code": CONTRACT_BREACH_FRAMEWORK_V1.classification_code,
            "confidence": 0.9,
            "rationale": "诉讼请求指向合同价款支付。",
        },
        "claims": [
            {
                "claim_key": "claim-payment-1",
                "claim_type": "PAYMENT_OBLIGATION",
                "requested_relief": "请求支付已到期合同价款。",
                "elements": elements,
            }
        ],
        "fact_links": [
            {
                "claim_key": "claim-payment-1",
                "element_key": definition.elements[0].key,
                "fact_id": 101,
                "fact_version": 2,
                "fact_content_hash": "a" * 64,
                "relation_type": "supports",
                "confidence": 0.9,
            }
        ],
        "issue_nodes": [
            {
                "node_key": "issue-payment-due",
                "claim_key": "claim-payment-1",
                "element_key": "payment_due",
                "node_type": "element",
                "title": "付款义务是否已届履行期限",
                "issue_type": "履行期限争点",
            }
        ],
    }


def validation_codes(payload: dict, *, allowed_fact_ids: set[int] | None = None) -> set[str]:
    candidate = ContractReasoningCandidate.model_validate(payload)
    result = validate_contract_reasoning(
        candidate,
        allowed_fact_ids={101} if allowed_fact_ids is None else allowed_fact_ids,
    )
    return {error.code for error in result.errors}


def test_valid_contract_reasoning_candidate_passes() -> None:
    candidate = ContractReasoningCandidate.model_validate(valid_candidate_payload())

    result = validate_contract_reasoning(candidate, allowed_fact_ids={101})

    assert result.valid is True
    assert result.errors == []


def test_validator_rejects_fact_outside_adopted_fact_set() -> None:
    assert "fact_not_allowed" in validation_codes(valid_candidate_payload(), allowed_fact_ids={202})


def test_validator_rejects_modified_fact_snapshot() -> None:
    payload = valid_candidate_payload()
    candidate = ContractReasoningCandidate.model_validate(payload)
    reference = ReasoningFactReference(fact_id=101, fact_version=2, fact_content_hash="b" * 64)

    result = validate_contract_reasoning(
        candidate,
        allowed_fact_ids={101},
        allowed_fact_references={101: reference},
    )

    assert "fact_reference_mismatch" in {error.code for error in result.errors}


def test_validator_requires_server_owned_elements() -> None:
    payload = valid_candidate_payload()
    payload["claims"][0]["elements"] = payload["claims"][0]["elements"][:-1]

    assert "missing_required_element" in validation_codes(payload)


def test_validator_rejects_missing_fact_assessed_as_satisfied() -> None:
    payload = valid_candidate_payload()
    payload["claims"][0]["elements"][0]["fact_status"] = "missing"

    assert "missing_fact_marked_satisfied" in validation_codes(payload)


def test_validator_rejects_issue_tree_cycle() -> None:
    payload = valid_candidate_payload()
    first = payload["issue_nodes"][0]
    first["parent_node_key"] = "issue-contract-binding"
    payload["issue_nodes"].append(
        {
            "node_key": "issue-contract-binding",
            "parent_node_key": first["node_key"],
            "claim_key": "claim-payment-1",
            "element_key": "contract_binding",
            "node_type": "threshold",
            "title": "合同是否成立并对双方具有拘束力",
            "issue_type": "合同效力争点",
        }
    )

    assert "issue_tree_cycle" in validation_codes(payload)


def test_validator_rejects_unverified_statutory_reference() -> None:
    payload = deepcopy(valid_candidate_payload())
    payload["claims"][0]["legal_basis_hypothesis"] = "依据某法第五百条，应承担责任。"

    assert "unverified_statutory_reference" in validation_codes(payload)
