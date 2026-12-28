from __future__ import annotations

import time

from ..errors import LegalReasoningRuntimeError
from ..frameworks.contract_breach_v1 import CONTRACT_BREACH_FRAMEWORK_V1
from ..hashing import canonical_hash, fact_content_hash
from ..providers.base import ReasoningProvider, build_provider_request
from ..schemas import ReasoningFactReference, ReasoningInputContext, ReasoningInputFact
from ..validator import validate_contract_reasoning
from .cases import CONTRACT_REASONING_BENCHMARK_CASES
from .environment import build_environment_fingerprint
from .failures import classify_provider_failure, measurement_statuses
from .schemas import BenchmarkCase, BenchmarkReport
from .scorer import aggregate_claim_types, aggregate_scores, failed_score, score_candidate


class ContractReasoningBenchmarkRunner:
    """Database-free benchmark runner for completely fictional contract cases."""

    def __init__(self, provider: ReasoningProvider) -> None:
        self.provider = provider

    def run(
        self,
        cases: tuple[BenchmarkCase, ...] = CONTRACT_REASONING_BENCHMARK_CASES,
        *,
        execution_mode: str = "real_provider",
    ) -> BenchmarkReport:
        scores = tuple(self._run_case(index, case) for index, case in enumerate(cases, start=1))
        categories = sorted({case.category for case in cases})
        by_category = {
            category: aggregate_scores(
                tuple(score for score in scores if score.category == category)
            )
            for category in categories
        }
        model = next(
            (score.model for score in scores if score.model),
            getattr(self.provider, "model_name", None),
        )
        prompt_version = next(
            (score.prompt_version for score in scores if score.prompt_version), None
        )
        if prompt_version is None and hasattr(self.provider, "prompt_registry"):
            try:
                prompt_version = self.provider.prompt_registry.resolve(
                    CONTRACT_BREACH_FRAMEWORK_V1.code
                ).version
            except KeyError:
                prompt_version = None
        measurement_status, structural_status, quality_status = measurement_statuses(scores)
        return BenchmarkReport(
            provider=self.provider.provider_code,
            model=model,
            prompt_version=prompt_version,
            execution_mode=execution_mode,
            measurement_status=measurement_status,
            structural_validity_status=structural_status,
            quality_metrics_status=quality_status,
            environment_fingerprint=build_environment_fingerprint(
                provider=self.provider.provider_code,
                model=model,
                prompt_version=prompt_version,
                cases=cases,
            ),
            scores=scores,
            overall=aggregate_scores(scores),
            by_category=by_category,
            by_claim_type=aggregate_claim_types(scores),
            limitations=(
                "All benchmark matters and facts are fictional and do not measure performance on confidential client material.",
                "The lawyer modification rate is an automated reference-delta proxy, not observed edits by practicing lawyers.",
                "Scores measure structured Contract Agent V1 output and do not measure legal authority retrieval or judicial prediction.",
            ),
        )

    def _run_case(self, sequence: int, case: BenchmarkCase):
        context = _context(sequence, case)
        request = build_provider_request(
            context,
            CONTRACT_BREACH_FRAMEWORK_V1,
            privacy_mode=self.provider.privacy_mode,
        )
        started = time.monotonic()
        try:
            response = self.provider.generate(request)
            references = {
                fact.id: ReasoningFactReference(
                    fact_id=fact.id,
                    fact_version=fact.fact_version,
                    fact_content_hash=fact.content_hash,
                )
                for fact in context.facts
            }
            validation = validate_contract_reasoning(
                response.candidate,
                allowed_fact_ids=set(references),
                allowed_fact_references=references,
                framework=CONTRACT_BREACH_FRAMEWORK_V1,
            )
            if not validation.valid:
                first_error = validation.errors[0] if validation.errors else None
                return failed_score(
                    case,
                    provider=response.provider_code,
                    model=response.model_name,
                    prompt_version=response.prompt_version,
                    error_code="framework_validation_failed",
                    failure_category="framework_validation",
                    error_details=(
                        {
                            "validation_stage": "framework_validator",
                            "path": first_error.path,
                            "rule": first_error.code,
                        }
                        if first_error is not None
                        else {"validation_stage": "framework_validator"}
                    ),
                    latency_ms=_latency(started),
                )
            return score_candidate(
                case,
                response.candidate,
                provider=response.provider_code,
                model=response.model_name,
                prompt_version=response.prompt_version,
                latency_ms=_latency(started),
            )
        except LegalReasoningRuntimeError as error:
            safe_details = _safe_error_details(error.details)
            return failed_score(
                case,
                provider=self.provider.provider_code,
                model=getattr(self.provider, "model_name", None),
                prompt_version=None,
                error_code=error.code,
                failure_category=classify_provider_failure(error.code, safe_details),
                error_details=safe_details,
                latency_ms=_latency(started),
            )


def _context(sequence: int, case: BenchmarkCase) -> ReasoningInputContext:
    facts = [
        ReasoningInputFact(
            id=index,
            content=content,
            fact_version=1,
            content_hash=fact_content_hash(content),
        )
        for index, content in enumerate(case.facts, start=1)
    ]
    return ReasoningInputContext(
        case_id=10_000 + sequence,
        case_type=case.case_type,
        claims=case.claims,
        defenses=case.defenses,
        procedural_posture=case.procedural_posture,
        facts=facts,
        fact_version=1,
        redaction_digest=canonical_hash({"benchmark_case": case.key, "confirmed": True}),
    )


def _latency(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))


def _safe_error_details(details: dict[str, object]) -> dict[str, object]:
    allowed = {
        "validation_stage",
        "path",
        "rule",
        "error_type",
        "error_count",
        "remote_status",
        "builder_details",
    }
    return {
        key: value
        for key, value in details.items()
        if key in allowed
        and (
            isinstance(value, (str, int, float, bool, type(None)))
            or (
                key == "builder_details"
                and isinstance(value, dict)
                and all(
                    isinstance(item_key, str)
                    and isinstance(item_value, (str, int, float, bool, type(None)))
                    for item_key, item_value in value.items()
                )
            )
        )
    }
