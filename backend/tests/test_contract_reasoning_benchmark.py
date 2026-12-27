from __future__ import annotations

from app.services.legal_reasoning.benchmark import (
    CONTRACT_REASONING_BENCHMARK_CASES,
    V3_FAILED_CASE_KEYS,
    ContractReasoningBenchmarkRunner,
    benchmark_suite,
)
from app.services.legal_reasoning.benchmark.environment import build_environment_fingerprint
from app.services.legal_reasoning.benchmark.failures import classify_provider_failure
from app.services.legal_reasoning.benchmark.report import render_markdown
from app.services.legal_reasoning.errors import PROVIDER_UNAVAILABLE, LegalReasoningRuntimeError
from app.services.legal_reasoning.providers.fake_reasoning import FakeReasoningProvider
from app.services.legal_reasoning.providers.glm_reasoning import GLMReasoningProvider
from scripts.run_contract_reasoning_benchmark import _provider_environment
from tests.test_legal_reasoning_real_providers import (
    StubTransport,
    controlled_draft_payload,
    external_request,
)


def test_benchmark_has_twenty_fictional_cases_with_balanced_categories() -> None:
    assert len(CONTRACT_REASONING_BENCHMARK_CASES) == 20
    assert len({case.key for case in CONTRACT_REASONING_BENCHMARK_CASES}) == 20
    category_counts = {
        category: sum(case.category == category for case in CONTRACT_REASONING_BENCHMARK_CASES)
        for category in {case.category for case in CONTRACT_REASONING_BENCHMARK_CASES}
    }
    assert category_counts == {
        "sale": 5,
        "construction": 5,
        "technical_service": 5,
        "termination": 5,
    }
    assert all("虚构" in case.title for case in CONTRACT_REASONING_BENCHMARK_CASES)
    assert all(case.expected_claim_types for case in CONTRACT_REASONING_BENCHMARK_CASES)
    assert all(case.expected_fact_links for case in CONTRACT_REASONING_BENCHMARK_CASES)


def test_benchmark_runner_scores_all_cases_without_database_or_network() -> None:
    report = ContractReasoningBenchmarkRunner(FakeReasoningProvider()).run(
        execution_mode="reference_validation"
    )

    assert report.overall.case_count == 20
    assert report.overall.valid_case_count == 20
    assert set(report.by_category) == {"sale", "construction", "technical_service", "termination"}
    assert set(report.by_claim_type) == {
        "BREACH_DAMAGES",
        "LIQUIDATED_DAMAGES",
        "PAYMENT_OBLIGATION",
        "RESTITUTION_AFTER_TERMINATION",
        "SPECIFIC_PERFORMANCE",
        "TERMINATION_FOR_BREACH",
    }
    assert report.overall.classification_accuracy == 1
    assert report.measurement_status == "measured"
    assert report.structural_validity_status == "measured"
    assert report.quality_metrics_status == "measured"
    assert len(report.environment_fingerprint.fingerprint_sha256) == 64
    assert len(report.environment_fingerprint.case_set_sha256) == 64
    assert 0 <= report.overall.claim_f1 < 1
    assert 0 <= report.overall.lawyer_modification_rate_proxy <= 1
    assert "not observed edits" in " ".join(report.limitations)

    markdown = render_markdown(report)
    assert "Contract Reasoning Benchmark Report" in markdown
    assert "FAKE_REASONING_PROVIDER" in markdown
    assert "Modification proxy" in markdown
    assert "Claim-Type Scores" in markdown
    assert "Automated Failure Analysis" in markdown
    assert "Not performed by the automated runner" in markdown
    assert "Evaluation status: `completed`" in markdown
    assert "Measurement: `measured`" in markdown
    assert "Execution Environment" in markdown
    assert "虚构零部件延期交付损失案" not in markdown


def test_report_marks_provider_connection_failure_as_non_scorable() -> None:
    class UnavailableProvider:
        provider_code = "UNAVAILABLE_REAL_PROVIDER"
        privacy_mode = "REDACTED_EXTERNAL"
        model_name = "unreachable-model"

        def generate(self, request):
            raise LegalReasoningRuntimeError(PROVIDER_UNAVAILABLE, "network unavailable")

    report = ContractReasoningBenchmarkRunner(UnavailableProvider()).run(
        CONTRACT_REASONING_BENCHMARK_CASES[:1],
        execution_mode="real_provider",
    )
    markdown = render_markdown(report)

    assert report.overall.valid_case_count == 0
    assert report.measurement_status == "infrastructure_failed"
    assert report.structural_validity_status == "infrastructure_failed"
    assert report.quality_metrics_status == "infrastructure_failed"
    assert report.scores[0].failure_category == "unknown_infrastructure"
    assert "Evaluation status: `infrastructure_failed`" in markdown
    assert "Model quality was not evaluated" in markdown
    assert "| All | 1 | not measured | infrastructure failed |" in markdown
    assert "case not scorable: legal_reasoning_provider_unavailable" in markdown


def test_report_includes_safe_validation_diagnostics_without_raw_response() -> None:
    class InvalidProvider:
        provider_code = "INVALID_REAL_PROVIDER"
        privacy_mode = "REDACTED_EXTERNAL"
        model_name = "invalid-model"

        def generate(self, request):
            raise LegalReasoningRuntimeError(
                "legal_reasoning_provider_invalid_response",
                "invalid output",
                details={
                    "validation_stage": "json_schema",
                    "path": "$.claims",
                    "rule": "required",
                    "raw_response": "must-not-appear",
                },
            )

    report = ContractReasoningBenchmarkRunner(InvalidProvider()).run(
        CONTRACT_REASONING_BENCHMARK_CASES[:1],
        execution_mode="real_provider",
    )
    markdown = render_markdown(report)

    assert "validation_stage=json_schema" in markdown
    assert "path=$.claims" in markdown
    assert "rule=required" in markdown
    assert "must-not-appear" not in markdown
    assert report.measurement_status == "measured"
    assert report.structural_validity_status == "measured"
    assert report.quality_metrics_status == "not_measured"
    assert report.scores[0].failure_category == "response_schema"


def test_environment_fingerprint_is_stable_and_case_set_sensitive() -> None:
    kwargs = {
        "provider": "GLM_REASONING",
        "model": "glm-test",
        "prompt_version": "contract-reasoning.prompt.v2",
    }
    first = build_environment_fingerprint(cases=CONTRACT_REASONING_BENCHMARK_CASES[:1], **kwargs)
    second = build_environment_fingerprint(cases=CONTRACT_REASONING_BENCHMARK_CASES[:1], **kwargs)
    different = build_environment_fingerprint(
        cases=CONTRACT_REASONING_BENCHMARK_CASES[:2], **kwargs
    )

    assert first == second
    assert first.fingerprint_sha256 != different.fingerprint_sha256
    assert first.case_set_sha256 != different.case_set_sha256
    assert "api" not in first.model_dump_json().lower()


def test_failed_cases_and_full_suites_are_fixed_and_ordered() -> None:
    failed_cases = benchmark_suite("failed-cases")
    full = benchmark_suite("full")

    assert tuple(case.key for case in failed_cases) == V3_FAILED_CASE_KEYS
    assert len(failed_cases) == 6
    assert full == CONTRACT_REASONING_BENCHMARK_CASES


def test_benchmark_cli_loads_provider_env_without_overriding_explicit_values(
    tmp_path, monkeypatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "ZHIPU_API_KEY=from-file\nZHIPU_MODEL=from-file-model\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("ZHIPU_API_KEY", raising=False)
    monkeypatch.setenv("ZHIPU_MODEL", "explicit-model")

    environment = _provider_environment(env_file)

    assert environment["ZHIPU_API_KEY"] == "from-file"
    assert environment["ZHIPU_MODEL"] == "explicit-model"


def test_provider_failure_taxonomy_distinguishes_infrastructure_and_output_failures() -> None:
    assert (
        classify_provider_failure(
            "legal_reasoning_provider_unavailable", {"error_type": "gaierror"}
        )
        == "dns_resolution"
    )
    assert (
        classify_provider_failure(
            "legal_reasoning_provider_authentication_failed", {"remote_status": 401}
        )
        == "authentication"
    )
    assert (
        classify_provider_failure(
            "legal_reasoning_provider_authentication_failed", {"remote_status": 403}
        )
        == "authorization"
    )
    assert (
        classify_provider_failure("legal_reasoning_provider_unavailable", {"remote_status": 503})
        == "provider_5xx"
    )
    assert (
        classify_provider_failure(
            "legal_reasoning_provider_invalid_response", {"validation_stage": "json_schema"}
        )
        == "response_schema"
    )
    assert (
        classify_provider_failure(
            "legal_reasoning_provider_invalid_response", {"validation_stage": "provider_reference"}
        )
        == "response_reference"
    )


def test_benchmark_report_includes_controlled_builder_diagnostics() -> None:
    request = external_request()
    payload = controlled_draft_payload(request)
    payload["claims"][0]["element_assessments"].pop()
    provider = GLMReasoningProvider(
        StubTransport(
            {
                "choices": [
                    {"message": {"content": __import__("json").dumps(payload, ensure_ascii=False)}}
                ]
            }
        ),
        model_name="mock-model",
    )

    report = ContractReasoningBenchmarkRunner(provider).run(
        CONTRACT_REASONING_BENCHMARK_CASES[:1],
        execution_mode="mock_transport",
    )
    markdown = render_markdown(report)

    assert report.scores[0].error_details["rule"] == "element_assessment_count_mismatch"
    assert report.scores[0].error_details["path"] == "claims[0].element_assessments"
    assert report.scores[0].error_details["builder_details"] == {
        "claim_type": "BREACH_DAMAGES",
        "expected_count": 6,
        "actual_count": 5,
    }
    assert "rule=element_assessment_count_mismatch" in markdown
    assert "path=claims[0].element_assessments" in markdown
    assert (
        'builder_details={"actual_count":5,"claim_type":"BREACH_DAMAGES","expected_count":6}'
        in markdown
    )
