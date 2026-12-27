from __future__ import annotations

import json
import logging
from io import BytesIO

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app import models
from app.services.legal_reasoning.controlled_generation import ControlledReasoningDraft
from app.services.legal_reasoning.errors import (
    PROVIDER_AUTHENTICATION_FAILED,
    PROVIDER_CONFIGURATION_ERROR,
    PROVIDER_INVALID_RESPONSE,
    PROVIDER_PRIVACY_VIOLATION,
    PROVIDER_RATE_LIMITED,
    LegalReasoningRuntimeError,
)
from app.services.legal_reasoning.frameworks.contract_breach_v1 import CONTRACT_BREACH_FRAMEWORK_V1
from app.services.legal_reasoning.hashing import canonical_hash, fact_content_hash
from app.services.legal_reasoning.providers.base import build_provider_request
from app.services.legal_reasoning.providers.claude_reasoning import ClaudeReasoningProvider
from app.services.legal_reasoning.providers.factory import create_reasoning_provider
from app.services.legal_reasoning.providers.fake_reasoning import FakeReasoningProvider
from app.services.legal_reasoning.providers.glm_reasoning import GLMReasoningProvider
from app.services.legal_reasoning.providers.openai_reasoning import OpenAIReasoningProvider
from app.services.legal_reasoning.providers.structured_output import validate_structured_candidate
from app.services.legal_reasoning.providers.transport import (
    ReasoningHttpTransport,
    ReasoningTransportConfig,
)
from app.services.legal_reasoning.schemas import ReasoningInputContext, ReasoningInputFact
from app.services.legal_reasoning.service import LegalReasoningService
from app.services.legal_reasoning.validator import validate_contract_reasoning
from tests.test_legal_reasoning_service import add_ready_case


class StubTransport:
    def __init__(self, response: dict) -> None:
        self.response = response
        self.calls: list[dict] = []

    def post_json(self, payload, *, request_hash, extra_headers=None):
        self.calls.append(
            {
                "payload": payload,
                "request_hash": request_hash,
                "extra_headers": dict(extra_headers or {}),
            }
        )
        return self.response


class SequenceTransport(StubTransport):
    def __init__(self, responses: list[dict]) -> None:
        super().__init__({})
        self.responses = responses

    def post_json(self, payload, *, request_hash, extra_headers=None):
        super().post_json(payload, request_hash=request_hash, extra_headers=extra_headers)
        return self.responses[len(self.calls) - 1]


class StubHttpResponse:
    def __init__(self, payload: dict, status: int = 200) -> None:
        self.status = status
        self.body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.headers = {"Content-Length": str(len(self.body))}
        self.stream = BytesIO(self.body)

    def read(self, amount=None):
        return self.stream.read(amount)

    def close(self):
        return None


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


def external_request(*, redacted: bool = True):
    fact = ReasoningInputFact(
        id=1,
        content="卖方未在约定日期交付虚构货物。",
        fact_version=1,
        content_hash=fact_content_hash("卖方未在约定日期交付虚构货物。"),
    )
    context = ReasoningInputContext(
        case_id=9001,
        case_type="买卖合同纠纷",
        claims="请求赔偿虚构替代交易损失",
        defenses="主张损失不存在",
        procedural_posture="一审审理中",
        facts=[fact],
        fact_version=1,
        redaction_digest=canonical_hash("confirmed-redaction") if redacted else None,
    )
    return build_provider_request(
        context, CONTRACT_BREACH_FRAMEWORK_V1, privacy_mode="REDACTED_EXTERNAL"
    )


def candidate_payload(request) -> dict:
    return FakeReasoningProvider().generate(request).candidate.model_dump(mode="json")


def controlled_draft_payload(request) -> dict:
    template = next(item for item in request.claim_templates if item.code == "BREACH_DAMAGES")
    return {
        "claims": [
            {
                "claim_type": "BREACH_DAMAGES",
                "claim_reasoning": "已确认事实可能支持违约损害赔偿请求。",
                "element_assessments": [
                    {
                        "fact_status": "unknown",
                        "assessment": "uncertain",
                        "reasoning": f"需要审查{element.name}。",
                        "evidence_need": "需要律师复核证据。",
                        "research_question": element.legal_question,
                    }
                    for element in template.elements
                ],
            }
        ],
        "fact_links": [
            {
                "claim_index": 0,
                "element_index": 2,
                "fact_id": request.context.facts[0].id,
                "relation_type": "supports",
                "rationale": "该事实与违约行为要件相关。",
            }
        ],
        "issue_nodes": [
            {
                "claim_index": 0,
                "node_type": "claim",
                "title": "违约损害赔偿请求权是否成立",
                "issue_type": "请求权基础",
                "importance": "高",
            }
        ],
    }


@pytest.mark.parametrize(
    ("provider_type", "response_factory", "expected_code", "expected_prompt"),
    (
        (
            OpenAIReasoningProvider,
            lambda payload: {
                "choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]
            },
            "OPENAI_REASONING",
            "contract-reasoning.prompt.v2",
        ),
        (
            ClaudeReasoningProvider,
            lambda payload: {
                "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}]
            },
            "CLAUDE_REASONING",
            "contract-reasoning.prompt.v2",
        ),
    ),
)
def test_real_provider_adapters_follow_v1_and_validate_structured_output(
    provider_type,
    response_factory,
    expected_code,
    expected_prompt,
) -> None:
    request = external_request()
    transport = StubTransport(response_factory(candidate_payload(request)))
    provider = provider_type(transport, model_name="mock-model")

    response = provider.generate(request)

    assert response.interface_version == "reasoning-provider.v1"
    assert response.provider_code == expected_code
    assert response.provider_mode == "EXTERNAL"
    assert response.model_name == "mock-model"
    assert response.prompt_version == expected_prompt
    assert response.request_hash == request.request_hash
    assert transport.calls[0]["request_hash"] == request.request_hash
    encoded_request = json.dumps(transport.calls[0]["payload"], ensure_ascii=False)
    assert "RAW_FACTS_SENTINEL" not in encoded_request
    assert "Authorization" not in encoded_request
    assert "api_key" not in encoded_request


def test_glm_controlled_provider_adapter_builds_canonical_candidate() -> None:
    request = external_request()
    payload = controlled_draft_payload(request)
    transport = StubTransport(
        {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
    )

    response = GLMReasoningProvider(transport, model_name="mock-model").generate(request)

    assert response.prompt_version == "contract-reasoning.controlled.prompt.v1.1"
    assert response.candidate.claims[0].claim_key == "claim-1-breach-damages"
    assert response.candidate.claims[0].elements[0].element_key == "contract_binding"
    assert (
        response.candidate.fact_links[0].fact_content_hash == request.context.facts[0].content_hash
    )
    validation = validate_contract_reasoning(
        response.candidate,
        allowed_fact_ids={fact.id for fact in request.context.facts},
        framework=CONTRACT_BREACH_FRAMEWORK_V1,
    )
    assert validation.valid is True
    system_message = transport.calls[0]["payload"]["messages"][0]["content"]
    assert "ControlledReasoningDraft" in system_message
    assert "不得输出 element_key" in system_message
    user_message = json.loads(transport.calls[0]["payload"]["messages"][1]["content"])
    assert len(user_message["claim_options"]) == 6
    for claim_option in user_message["claim_options"]:
        expected_count = len(claim_option["elements"])
        assert claim_option["required_element_assessment_count"] == expected_count
        assert claim_option["required_element_indices"] == list(range(expected_count))
    breach_damages = next(
        option
        for option in user_message["claim_options"]
        if option["claim_type"] == "BREACH_DAMAGES"
    )
    assert breach_damages["required_element_assessment_count"] == 6
    assert breach_damages["required_element_indices"] == [0, 1, 2, 3, 4, 5]
    assert {"element_index", "name", "legal_question"} == set(
        user_message["claim_options"][0]["elements"][0]
    )
    assert "element_key" not in transport.calls[0]["payload"]["messages"][1]["content"]
    assert "不得省略、合并、筛选或重排任何 element" in system_message
    assert "fact_status=unknown、assessment=uncertain" in system_message
    draft_schema = ControlledReasoningDraft.model_json_schema()
    encoded_schema = json.dumps(draft_schema, ensure_ascii=False)
    for forbidden in (
        "element_key",
        "template_version",
        "element_type",
        "burden_party",
        "claim_key",
        "node_key",
    ):
        assert f'"{forbidden}"' not in encoded_schema


def test_controlled_draft_parsing_rejects_system_owned_fields() -> None:
    request = external_request()
    payload = controlled_draft_payload(request)
    payload["claims"][0]["claim_key"] = "model-owned-key"
    transport = StubTransport(
        {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
    )

    with pytest.raises(LegalReasoningRuntimeError) as error:
        GLMReasoningProvider(transport, model_name="mock-model").generate(request)

    assert error.value.details["validation_stage"] == "controlled_draft"
    assert error.value.details["rule"] == "extra_forbidden"


def test_controlled_provider_reports_builder_rule_path_and_details() -> None:
    request = external_request()
    payload = controlled_draft_payload(request)
    payload["claims"][0]["element_assessments"].pop()
    transport = StubTransport(
        {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
    )

    with pytest.raises(LegalReasoningRuntimeError) as error:
        GLMReasoningProvider(transport, model_name="mock-model").generate(request)

    assert error.value.details == {
        "validation_stage": "controlled_builder",
        "error_type": "ControlledGenerationError",
        "path": "claims[0].element_assessments",
        "rule": "element_assessment_count_mismatch",
        "builder_details": {
            "claim_type": "BREACH_DAMAGES",
            "expected_count": 6,
            "actual_count": 5,
        },
    }


def test_external_provider_requires_redacted_boundary_and_confirmed_digest() -> None:
    local_request = build_provider_request(
        external_request().context,
        CONTRACT_BREACH_FRAMEWORK_V1,
        privacy_mode="LOCAL_CONFIRMED_FACTS",
    )
    transport = StubTransport({})
    provider = OpenAIReasoningProvider(transport, model_name="mock-model")

    with pytest.raises(LegalReasoningRuntimeError) as error:
        provider.generate(local_request)
    assert error.value.code == PROVIDER_PRIVACY_VIOLATION

    with pytest.raises(LegalReasoningRuntimeError) as error:
        provider.generate(external_request(redacted=False))
    assert error.value.code == PROVIDER_PRIVACY_VIOLATION
    assert transport.calls == []


def test_json_schema_rejects_extra_or_missing_fields_before_pydantic() -> None:
    request = external_request()
    payload = candidate_payload(request)
    payload["unexpected"] = "forbidden"
    with pytest.raises(LegalReasoningRuntimeError) as error:
        validate_structured_candidate(payload)
    assert error.value.code == PROVIDER_INVALID_RESPONSE
    assert error.value.details["validation_stage"] == "json_schema"
    assert error.value.details["rule"] == "additionalProperties"


def test_external_provider_repairs_missing_required_field_once_without_changing_claims() -> None:
    request = external_request()
    valid = candidate_payload(request)
    invalid = json.loads(json.dumps(valid))
    del invalid["classification"]["rationale"]
    transport = SequenceTransport(
        [
            {"choices": [{"message": {"content": json.dumps(invalid, ensure_ascii=False)}}]},
            {"choices": [{"message": {"content": json.dumps(valid, ensure_ascii=False)}}]},
        ]
    )

    response = OpenAIReasoningProvider(transport, model_name="mock-model").generate(request)

    assert response.candidate.classification.rationale
    assert len(transport.calls) == 2
    repair_payload = json.dumps(transport.calls[1]["payload"], ensure_ascii=False)
    assert "一次且仅一次结构修复" in repair_payload
    assert "不得新增、删除、替换、重排请求权" in repair_payload


def test_external_provider_repairs_invalid_element_reference_once() -> None:
    request = external_request()
    valid = candidate_payload(request)
    invalid = json.loads(json.dumps(valid))
    invalid["claims"][0]["elements"][0]["element_key"] = "invented_element"
    transport = SequenceTransport(
        [
            {"choices": [{"message": {"content": json.dumps(invalid, ensure_ascii=False)}}]},
            {"choices": [{"message": {"content": json.dumps(valid, ensure_ascii=False)}}]},
        ]
    )

    response = OpenAIReasoningProvider(transport, model_name="mock-model").generate(request)

    assert response.candidate.claims[0].elements[0].element_key != "invented_element"
    assert len(transport.calls) == 2


def test_provider_reference_rejects_claim_type_template_mismatch() -> None:
    request = external_request()
    payload = candidate_payload(request)
    payload["claims"][0]["claim_type"] = "PAYMENT_OBLIGATION"

    with pytest.raises(LegalReasoningRuntimeError) as error:
        GLMReasoningProvider._validate_provider_candidate(payload, request)

    assert error.value.code == PROVIDER_INVALID_RESPONSE
    assert error.value.details == {
        "validation_stage": "provider_reference",
        "path": "claims.elements.element_key",
        "rule": "unknown_element_reference",
    }


def test_missing_claim_element_reaches_framework_validator_unchanged() -> None:
    request = external_request()
    payload = candidate_payload(request)
    removed = payload["claims"][0]["elements"].pop()
    payload["fact_links"] = [
        link for link in payload["fact_links"] if link["element_key"] != removed["element_key"]
    ]
    payload["issue_nodes"] = [
        node for node in payload["issue_nodes"] if node.get("element_key") != removed["element_key"]
    ]

    candidate = GLMReasoningProvider._validate_provider_candidate(payload, request)

    from app.services.legal_reasoning.validator import validate_contract_reasoning

    validation = validate_contract_reasoning(
        candidate,
        allowed_fact_ids={fact.id for fact in request.context.facts},
        framework=CONTRACT_BREACH_FRAMEWORK_V1,
    )
    assert "missing_required_element" in {item.code for item in validation.errors}


def test_external_provider_rejects_repair_that_changes_claim_selection() -> None:
    request = external_request()
    initial = candidate_payload(request)
    del initial["classification"]["rationale"]
    changed = candidate_payload(request)
    changed["claims"][0]["claim_type"] = "SPECIFIC_PERFORMANCE"
    transport = SequenceTransport(
        [
            {"choices": [{"message": {"content": json.dumps(initial, ensure_ascii=False)}}]},
            {"choices": [{"message": {"content": json.dumps(changed, ensure_ascii=False)}}]},
        ]
    )

    with pytest.raises(LegalReasoningRuntimeError) as error:
        OpenAIReasoningProvider(transport, model_name="mock-model").generate(request)

    assert error.value.code == PROVIDER_INVALID_RESPONSE
    assert len(transport.calls) == 2


def test_factory_defaults_fake_and_never_falls_back_on_bad_external_configuration() -> None:
    assert isinstance(create_reasoning_provider(environment={}), FakeReasoningProvider)
    with pytest.raises(LegalReasoningRuntimeError) as error:
        create_reasoning_provider(environment={"LEGAL_REASONING_PROVIDER": "openai"})
    assert error.value.code == PROVIDER_CONFIGURATION_ERROR
    with pytest.raises(LegalReasoningRuntimeError) as error:
        create_reasoning_provider(environment={"LEGAL_REASONING_PROVIDER": "unknown"})
    assert error.value.code == PROVIDER_CONFIGURATION_ERROR


def test_http_transport_does_not_log_token_prompt_or_response(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "reasoning-secret-token"
    prompt_marker = "CONFIDENTIAL_PROMPT_MARKER"
    response_marker = "CONFIDENTIAL_RESPONSE_MARKER"

    def sender(request, timeout, context):
        assert request.headers["Authorization"] == f"Bearer {secret}"
        return StubHttpResponse({"result": response_marker})

    transport = ReasoningHttpTransport(
        ReasoningTransportConfig(
            url="https://reasoning.invalid/v1/messages",
            api_key=secret,
            provider_name="TEST_PROVIDER",
        ),
        sender=sender,
    )
    with caplog.at_level(logging.INFO):
        result = transport.post_json({"messages": [prompt_marker]}, request_hash="a" * 64)

    assert result == {"result": response_marker}
    logs = caplog.text
    assert secret not in logs
    assert prompt_marker not in logs
    assert response_marker not in logs
    assert "Authorization" not in logs


@pytest.mark.parametrize(
    ("status", "expected_code"),
    (
        (401, PROVIDER_AUTHENTICATION_FAILED),
        (403, PROVIDER_AUTHENTICATION_FAILED),
        (429, PROVIDER_RATE_LIMITED),
    ),
)
def test_http_transport_maps_provider_status_without_retry(status: int, expected_code: str) -> None:
    call_count = 0

    def sender(request, timeout, context):
        nonlocal call_count
        call_count += 1
        return StubHttpResponse({}, status=status)

    transport = ReasoningHttpTransport(
        ReasoningTransportConfig(
            url="https://reasoning.invalid/v1/messages",
            api_key="secret",
            provider_name="TEST_PROVIDER",
        ),
        sender=sender,
    )
    with pytest.raises(LegalReasoningRuntimeError) as error:
        transport.post_json({"messages": []}, request_hash="b" * 64)
    assert error.value.code == expected_code
    assert call_count == 1


def test_service_persists_real_provider_prompt_and_hash_metadata(db: Session) -> None:
    case_id = add_ready_case(db)
    case = db.get(models.Case, case_id)
    document = models.Document(
        case_id=case_id, filename="fictional.txt", file_type="txt", raw_text="not-read"
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case_id,
            document_id=document.id,
            source_checksum="d" * 64,
            version=1,
            status="confirmed",
            redacted_text="fictional redacted material",
            analysis_mode="redacted",
            source_material_version=case.material_version,
        )
    )
    db.commit()
    from app.services.legal_reasoning.input_boundary import assemble_reasoning_input

    request = build_provider_request(
        assemble_reasoning_input(db, case),
        CONTRACT_BREACH_FRAMEWORK_V1,
        privacy_mode="REDACTED_EXTERNAL",
    )
    transport = StubTransport(
        {
            "choices": [
                {"message": {"content": json.dumps(candidate_payload(request), ensure_ascii=False)}}
            ]
        }
    )
    provider = OpenAIReasoningProvider(transport, model_name="mock-model")

    snapshot = LegalReasoningService(db, provider=provider).generate_reasoning_snapshot(case_id)
    metadata = json.loads(snapshot.ai_output.meta_json)

    assert snapshot.prompt_version == "contract-reasoning.prompt.v2"
    assert metadata["provider"] == "OPENAI_REASONING"
    assert metadata["provider_model"] == "mock-model"
    assert metadata["prompt_version"] == "contract-reasoning.prompt.v2"
    assert len(metadata["provider_request_hash"]) == 64
    assert len(metadata["provider_response_hash"]) == 64
    assert "raw_response" not in metadata


def test_framework_validator_rejects_structured_but_tampered_template(db: Session) -> None:
    case_id = add_ready_case(db)
    case = db.get(models.Case, case_id)
    document = models.Document(
        case_id=case_id, filename="fictional.txt", file_type="txt", raw_text="not-read"
    )
    db.add(document)
    db.flush()
    db.add(
        models.RedactionRecord(
            case_id=case_id,
            document_id=document.id,
            source_checksum="e" * 64,
            version=1,
            status="confirmed",
            redacted_text="fictional redacted material",
            analysis_mode="redacted",
            source_material_version=case.material_version,
        )
    )
    db.commit()
    from app.services.legal_reasoning.input_boundary import assemble_reasoning_input

    request = build_provider_request(
        assemble_reasoning_input(db, case),
        CONTRACT_BREACH_FRAMEWORK_V1,
        privacy_mode="REDACTED_EXTERNAL",
    )
    payload = candidate_payload(request)
    payload["claims"][0]["elements"][0]["name"] = "模型擅自修改的要件"
    transport = StubTransport(
        {"choices": [{"message": {"content": json.dumps(payload, ensure_ascii=False)}}]}
    )
    provider = OpenAIReasoningProvider(transport, model_name="mock-model")

    from app.services.legal_reasoning.errors import LegalReasoningValidationError

    with pytest.raises(LegalReasoningValidationError) as error:
        LegalReasoningService(db, provider=provider).generate_reasoning_snapshot(case_id)
    assert any(item["code"] == "element_template_content_mismatch" for item in error.value.details)
    assert db.query(models.LegalReasoningSnapshot).filter_by(case_id=case_id).count() == 0
