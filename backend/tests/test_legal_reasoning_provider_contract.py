from __future__ import annotations

import json

import pytest
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_reasoning.input_boundary import assemble_reasoning_input
from app.services.legal_reasoning.providers.base import (
    PROVIDER_INTERFACE_VERSION,
    ReasoningProvider,
    ReasoningProviderResponse,
    build_provider_request,
)
from app.services.legal_reasoning.providers.fake_reasoning import FakeReasoningProvider
from app.services.legal_reasoning.registry import DEFAULT_FRAMEWORK_REGISTRY, LegalFrameworkAdapter
from app.services.legal_reasoning.review_service import LegalReasoningReviewService
from app.services.legal_reasoning.router import get_framework
from app.services.legal_reasoning.service import LegalReasoningService
from tests.test_legal_reasoning_service import add_ready_case


@pytest.fixture()
def db() -> Session:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    models.Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_fake_provider_implements_versioned_request_response_interface(db: Session) -> None:
    case_id = add_ready_case(db)
    context = assemble_reasoning_input(db, db.get(models.Case, case_id))
    adapter = get_framework("contract")
    provider = FakeReasoningProvider()
    request = build_provider_request(context, adapter.definition)

    response = provider.generate(request)

    assert isinstance(provider, ReasoningProvider)
    assert request.interface_version == PROVIDER_INTERFACE_VERSION
    assert request.privacy_mode == "LOCAL_CONFIRMED_FACTS"
    assert response.interface_version == PROVIDER_INTERFACE_VERSION
    assert response.provider_code == "FAKE_REASONING_PROVIDER"
    assert response.provider_mode == "FAKE"
    assert response.request_hash == request.request_hash
    assert response.candidate.framework_code == adapter.definition.code
    assert len(request.claim_templates) == 6
    assert all(template.applicability_signals for template in request.claim_templates)
    assert all(template.exclusion_signals for template in request.claim_templates)
    assert all(template.compatible_reliefs for template in request.claim_templates)
    assert {
        element.template_version for claim in request.claim_templates for element in claim.elements
    } == {"contract-elements-v1"}
    assert not hasattr(response, "raw_response")


def test_provider_hashes_are_deterministic_and_tampering_is_rejected(db: Session) -> None:
    case_id = add_ready_case(db)
    context = assemble_reasoning_input(db, db.get(models.Case, case_id))
    adapter = get_framework("contract")
    first_request = build_provider_request(context, adapter.definition)
    second_request = build_provider_request(context, adapter.definition)
    response = FakeReasoningProvider().generate(first_request)

    assert first_request.request_hash == second_request.request_hash
    with pytest.raises(ValidationError):
        ReasoningProviderResponse.model_validate(
            {**response.model_dump(mode="json"), "response_hash": "0" * 64}
        )


def test_framework_registry_is_immutable_and_contract_adapter_remains_compatible(
    db: Session,
) -> None:
    case_id = add_ready_case(db)
    context = assemble_reasoning_input(db, db.get(models.Case, case_id))
    descriptions = DEFAULT_FRAMEWORK_REGISTRY.describe()
    adapter = DEFAULT_FRAMEWORK_REGISTRY.resolve("contract")

    candidate = adapter.analyze(context)

    assert isinstance(adapter, LegalFrameworkAdapter)
    assert descriptions == (
        {
            "classification": "contract",
            "framework_code": "contract.breach_liability.v1",
            "methodology_version": "contract-breach-v1",
        },
    )
    assert candidate.framework_code == "contract.breach_liability.v1"
    assert adapter.last_response is not None
    with pytest.raises(KeyError):
        DEFAULT_FRAMEWORK_REGISTRY.resolve("tort")


def test_runtime_persists_provider_audit_metadata(db: Session) -> None:
    case_id = add_ready_case(db)

    snapshot = LegalReasoningService(db).generate_reasoning_snapshot(case_id)
    metadata = json.loads(snapshot.ai_output.meta_json)

    assert metadata["provider"] == "FAKE_REASONING_PROVIDER"
    assert metadata["provider_mode"] == "FAKE"
    assert metadata["provider_model"] == "deterministic-fixture-v1"
    assert len(metadata["provider_request_hash"]) == 64
    assert len(metadata["provider_response_hash"]) == 64
    workspace = LegalReasoningReviewService(db).get_workspace(case_id, snapshot.id)
    assert workspace["contract_version"] == "legal-reasoning.dto.v1"
