from __future__ import annotations

import os

import pytest

from app.services.legal_reasoning.benchmark import ContractReasoningBenchmarkRunner
from app.services.legal_reasoning.providers.factory import create_reasoning_provider

_OPTED_IN = (
    os.getenv("RUN_REASONING_INTEGRATION_TESTS", "").strip() == "1"
    and os.getenv("RUN_CONTRACT_REASONING_BENCHMARK", "").strip() == "1"
)


@pytest.mark.skipif(
    not _OPTED_IN, reason="real reasoning benchmark requires two explicit opt-in flags"
)
def test_opt_in_real_contract_reasoning_benchmark() -> None:
    provider_name = os.getenv("LEGAL_REASONING_PROVIDER", "").strip().lower()
    if provider_name not in {"openai", "claude", "glm"}:
        pytest.skip("LEGAL_REASONING_PROVIDER must select openai, claude, or glm")
    provider = create_reasoning_provider()

    report = ContractReasoningBenchmarkRunner(provider).run(execution_mode="real_provider")

    assert report.overall.case_count == 20
    assert report.provider != "FAKE_REASONING_PROVIDER"
