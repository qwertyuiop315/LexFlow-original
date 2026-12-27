from __future__ import annotations

from statistics import fmean
from unittest.mock import patch

from ...skills.labor.employment_relationship_v1 import (
    EmploymentRelationshipContext,
    EmploymentRelationshipSkillV1,
)
from ...skills.labor.termination_analysis_v1 import (
    LaborTerminationContext,
    LaborTerminationSkillV1,
)
from ...skills.legal_research.legal_support_planning_v1 import (
    LegalSupportPlanContext,
    LegalSupportPlanningSkillV1,
)
from ...skills.legal_research.norm_validation_v1 import (
    NormValidationContext,
    NormValidationSkillV1,
)
from ...skills.litigation.claim_analysis_v1 import (
    ClaimAnalysisContext,
    ClaimAnalysisSkillV1,
    _fallback_claims_dict,
)
from ...skills.litigation.evidence_analysis_v1 import (
    EvidenceAnalysisSkillV1,
    EvidenceContext,
)
from ...skills.litigation.quality_review_v1 import (
    LegalAnalysisQualityContext,
    LegalAnalysisQualityReviewSkillV1,
)
from .dataset import LEGAL_INTELLIGENCE_VALIDATION_CASES
from .metrics import (
    coverage_metric,
    precision_metric,
    simulate_workflow_efficiency,
    term_recall_metric,
    traceability_complete,
)
from .schemas import (
    CaseValidationResult,
    LegalIntelligenceValidationReport,
    MetricResult,
    SkillValidationResult,
    ValidationCase,
)


class LegalIntelligenceValidationRunner:
    """Run an offline, non-production validation of legal Skill contracts.

    No model or MCP call is made. LLM-required quality remains explicitly
    ``not_measured``. The runner exercises deterministic review-only paths and
    verifies that their output remains bounded by supplied case data.
    """

    def run(
        self,
        cases: tuple[ValidationCase, ...] = LEGAL_INTELLIGENCE_VALIDATION_CASES,
    ) -> LegalIntelligenceValidationReport:
        results = tuple(self._run_case(index, case) for index, case in enumerate(cases, start=1))
        trace_values = [
            float(skill.traceability_complete)
            for result in results
            for skill in result.skills
            if skill.status == "measured"
        ]
        aggregate = (
            MetricResult(
                name="skill_traceability_completeness",
                status="measured",
                value=fmean(trace_values) if trace_values else 0.0,
                numerator=sum(int(value) for value in trace_values),
                denominator=len(trace_values),
                execution_basis="reference_validation",
            ),
            *self._aggregate_named_metrics(results),
            _not_measured("real_llm_skill_quality", "需要显式联网运行和独立人工金标准评审。"),
            _not_measured(
                "real_mcp_retrieval_quality",
                "本数据集不包含或伪造真实裁判案例，未调用北大法宝 MCP。",
            ),
            _not_measured("observed_lawyer_time_saving", "尚未开展执业律师计时可用性研究。"),
        )
        return LegalIntelligenceValidationReport(
            validation_version="legal-intelligence-validation.v1",
            dataset_type="synthetic_deidentified",
            case_count=len(results),
            cases=results,
            aggregate_metrics=aggregate,
            real_llm_status="not_measured",
            real_mcp_status="not_measured",
            limitations=(
                "全部案件均为合成脱敏验证材料，不是真实法院案件或裁判结果。",
                "离线指标验证方法覆盖、输入边界和审计契约，不代表模型法律判断准确率。",
                "效率对比是固定流程操作模拟，不是律师工时、满意度或生产率实测。",
                "真实 LLM、法规 MCP 和类案 MCP 的召回、排序与内容质量未在本次离线运行中测量。",
            ),
        )

    @staticmethod
    def _aggregate_named_metrics(
        results: tuple[CaseValidationResult, ...],
    ) -> tuple[MetricResult, ...]:
        grouped: dict[str, list[MetricResult]] = {}
        for result in results:
            for skill in result.skills:
                for metric in skill.metrics:
                    if metric.status == "measured" and metric.value is not None:
                        grouped.setdefault(metric.name, []).append(metric)
        return tuple(
            MetricResult(
                name=f"aggregate:{name}",
                status="measured",
                value=fmean(item.value for item in items if item.value is not None),
                numerator=sum(item.numerator for item in items),
                denominator=sum(item.denominator for item in items),
                execution_basis=(
                    "reference_validation"
                    if all(item.execution_basis == "reference_validation" for item in items)
                    else "deterministic_review_only"
                ),
                note="跨合成脱敏案件宏平均。",
            )
            for name, items in sorted(grouped.items())
        )

    def _run_case(self, sequence: int, case: ValidationCase) -> CaseValidationResult:
        skills: list[SkillValidationResult] = []

        claim_context = ClaimAnalysisContext(
            case_id=sequence,
            case_type=case.case_type,
            request_goal=case.request_goal,
            facts=list(case.facts),
            issues=list(case.issues),
        )
        claim_result = ClaimAnalysisSkillV1().execute(
            claim_context,
            provider=_fallback_claims_dict(claim_context),
        )
        actual_claims = (
            {item.claim_type for item in claim_result.output.claims if item.applicable}
            if claim_result.output
            else set()
        )
        claim_framework = claim_result.output.framework_key if claim_result.output else "unknown"
        claim_metrics = (
            coverage_metric(
                "claim_recall",
                case.expected_applicable_claims,
                actual_claims,
                execution_basis="deterministic_review_only",
            ),
            precision_metric(
                "claim_precision",
                case.expected_applicable_claims,
                actual_claims,
                execution_basis="deterministic_review_only",
                note="验证请求目标关键词回退，不是法律适用准确率。",
            ),
            MetricResult(
                name="domain_framework_selected",
                status="measured",
                value=float(
                    claim_framework == case.domain
                    or (case.domain == "other" and claim_framework == "general")
                ),
                numerator=int(
                    claim_framework == case.domain
                    or (case.domain == "other" and claim_framework == "general")
                ),
                denominator=1,
                execution_basis="reference_validation",
                note=f"selected={claim_framework}",
            ),
        )
        skills.append(_skill_result(claim_result, claim_metrics))

        support_results = []
        all_slot_types: list[str] = []
        support_slots = []
        for issue_id, issue in enumerate(case.issues, start=1):
            support_result = LegalSupportPlanningSkillV1().execute(
                LegalSupportPlanContext(
                    case_id=sequence,
                    case_type=case.case_type,
                    issue_id=issue_id,
                    issue_title=issue,
                    elements=[issue],
                    burden_of_proof=["举证责任"]
                    if "burden_of_proof" in case.expected_support_slot_types
                    else [],
                    confirmed_facts=list(case.facts),
                    claim_types=list(case.expected_applicable_claims),
                    analysis_goal=case.request_goal,
                )
            )
            support_results.append(support_result)
            if support_result.output:
                all_slot_types.extend(slot.type for slot in support_result.output.support_slots)
                for slot in support_result.output.support_slots:
                    slot.issue_id = issue_id
                    slot.claim = next(iter(actual_claims), "")
                    support_slots.append(slot)
        support_metrics = (
            coverage_metric(
                "legal_support_slot_type_recall",
                case.expected_support_slot_types,
                all_slot_types,
                execution_basis="deterministic_review_only",
            ),
            coverage_metric(
                "issue_plan_coverage",
                range(1, len(case.issues) + 1),
                (result.output.issue_id for result in support_results if result.output),
                execution_basis="reference_validation",
            ),
        )
        skills.append(
            _combined_skill_result(
                "legal_support_planning_skill_v1",
                support_results,
                support_metrics,
            )
        )

        evidence_context = EvidenceContext(
            case_id=sequence,
            facts=list(case.facts),
            issues=list(case.issues),
            evidences=list(case.evidences),
            claims=list(actual_claims),
            elements=list(case.issues),
            support_slots=support_slots,
        )
        # Force the documented offline fallback without allowing an accidental
        # network request from a developer machine that happens to have a key.
        with patch(
            "app.agents.llm_provider.generate_structured",
            side_effect=RuntimeError("offline validation"),
        ):
            evidence_result = EvidenceAnalysisSkillV1().execute(evidence_context)
        evidence_rows = evidence_result.output.rows if evidence_result.output else []
        evidence_refs = [item for row in evidence_rows for item in row.supporting_evidence]
        evidence_metrics = (
            MetricResult(
                name="evidence_source_confinement",
                status="measured",
                value=float(set(evidence_refs) <= set(case.evidences)),
                numerator=int(set(evidence_refs) <= set(case.evidences)),
                denominator=1,
                execution_basis="reference_validation",
                note="输出证据必须是输入清单的子集；空引用不视为越界。",
            ),
            term_recall_metric(
                "specific_evidence_gap_recall",
                case.expected_evidence_gap_terms,
                [row.missing_reason for row in evidence_rows]
                + [row.strengthening_action for row in evidence_rows],
                execution_basis="deterministic_review_only",
            ),
            coverage_metric(
                "evidence_requirement_field_coverage",
                (
                    "evidence_requirement",
                    "burden_party",
                    "proof_standard",
                    "missing_reason",
                    "strengthening_action",
                ),
                _evidence_requirement_field_coverage(evidence_rows),
                execution_basis="reference_validation",
            ),
            coverage_metric(
                "evidence_three_properties_coverage",
                ("authenticity", "legality", "relevance"),
                _evidence_property_coverage(evidence_rows),
                execution_basis="reference_validation",
            ),
        )
        skills.append(_skill_result(evidence_result, evidence_metrics))

        norm_result = NormValidationSkillV1().execute(
            NormValidationContext(
                case_id=sequence,
                sources=[dict(item) for item in case.sources],
                facts=list(case.facts),
                case_date=case.case_date,
                territory=case.territory,
                subject=case.subject,
                procedure_stage=case.procedure_stage,
            )
        )
        norm_metrics = (
            coverage_metric(
                "norm_source_boundary_coverage",
                (str(item["citation_id"]) for item in case.sources),
                (str(item["source_id"]) for item in norm_result.output.source_reviews)
                if norm_result.output
                else (),
                execution_basis="reference_validation",
            ),
            term_recall_metric(
                "norm_risk_recall",
                case.expected_norm_risk_terms,
                norm_result.output.risks if norm_result.output else (),
                execution_basis="deterministic_review_only",
            ),
        )
        skills.append(_skill_result(norm_result, norm_metrics))

        if case.domain == "labor":
            employment_result = EmploymentRelationshipSkillV1().execute(
                EmploymentRelationshipContext(sequence, list(case.facts), list(case.issues))
            )
            skills.append(
                _skill_result(
                    employment_result,
                    (
                        coverage_metric(
                            "employment_factor_coverage",
                            case.expected_labor_factor_names,
                            (factor.name for factor in employment_result.output.factors)
                            if employment_result.output
                            else (),
                            execution_basis="deterministic_review_only",
                        ),
                    ),
                )
            )
            termination_result = LaborTerminationSkillV1().execute(
                LaborTerminationContext(sequence, list(case.facts), list(case.issues))
            )
            skills.append(
                _skill_result(
                    termination_result,
                    (
                        coverage_metric(
                            "termination_check_coverage",
                            case.expected_termination_check_names,
                            (check.check for check in termination_result.output.checks)
                            if termination_result.output
                            else (),
                            execution_basis="deterministic_review_only",
                        ),
                    ),
                )
            )

        quality_result = LegalAnalysisQualityReviewSkillV1().execute(
            LegalAnalysisQualityContext(
                case_id=sequence,
                draft=case.analysis_draft,
                facts=list(case.facts),
                issues=list(case.issues),
                sources=list(case.analysis_sources),
                evidence_gaps=list(case.analysis_evidence_gaps),
            )
        )
        quality_sections = []
        if quality_result.output:
            for name in (
                "source_coverage",
                "element_coverage",
                "strongest_counterarguments",
                "weak_points",
                "next_actions",
            ):
                if getattr(quality_result.output, name):
                    quality_sections.append(name)
        skills.append(
            _skill_result(
                quality_result,
                (
                    coverage_metric(
                        "quality_review_dimension_coverage",
                        (
                            "source_coverage",
                            "element_coverage",
                            "strongest_counterarguments",
                            "weak_points",
                            "next_actions",
                        ),
                        quality_sections,
                        execution_basis="deterministic_review_only",
                    ),
                ),
            )
        )

        blocker_count = sum(skill.status == "failed" for skill in skills)
        automatic_items = (
            len(claim_result.output.claims if claim_result.output else [])
            + len(evidence_rows)
            + len(all_slot_types)
            + len(norm_result.output.source_reviews if norm_result.output else [])
            + sum(len(skill.metrics) for skill in skills)
        )
        efficiency = simulate_workflow_efficiency(
            fact_count=len(case.facts),
            issue_count=len(case.issues),
            evidence_count=len(case.evidences),
            support_slot_count=max(1, len(set(all_slot_types))),
            source_count=len(case.sources),
            labor_factor_count=len(case.expected_labor_factor_names),
            termination_check_count=len(case.expected_termination_check_names),
            skill_output_count=len(skills),
            automatically_organized_items=automatic_items,
            blocker_count=blocker_count,
        )
        return CaseValidationResult(case_key=case.key, skills=tuple(skills), efficiency=efficiency)


def _skill_result(result, metrics: tuple[MetricResult, ...]) -> SkillValidationResult:
    invocation = result.invocation
    return SkillValidationResult(
        skill_name=invocation.skill_name,
        status="measured" if result.success else "failed",
        execution_basis=(
            "real_llm" if invocation.execution_mode == "llm" else "deterministic_review_only"
        ),
        metrics=metrics,
        traceability_complete=traceability_complete(invocation),
        review_required=invocation.review_status != "confirmed",
        findings=(() if result.success else (invocation.error_code or "skill_failed",)),
    )


def _combined_skill_result(
    name: str, results: list, metrics: tuple[MetricResult, ...]
) -> SkillValidationResult:
    success = all(result.success for result in results)
    return SkillValidationResult(
        skill_name=name,
        status="measured" if success else "failed",
        execution_basis="deterministic_review_only",
        metrics=metrics,
        traceability_complete=all(traceability_complete(result.invocation) for result in results),
        review_required=True,
        findings=tuple(
            result.invocation.error_code or "skill_failed"
            for result in results
            if not result.success
        ),
    )


def _evidence_property_coverage(rows) -> set[str]:
    covered: set[str] = set()
    for row in rows:
        for link in row.evidence_links:
            if link.authenticity_risk:
                covered.add("authenticity")
            if link.legality_risk:
                covered.add("legality")
            if link.relevance_risk:
                covered.add("relevance")
    return covered


def _evidence_requirement_field_coverage(rows) -> set[str]:
    fields = (
        "evidence_requirement",
        "burden_party",
        "proof_standard",
        "missing_reason",
        "strengthening_action",
    )
    return {
        field for field in fields if rows and all(bool(getattr(row, field, "")) for row in rows)
    }


def _not_measured(name: str, note: str) -> MetricResult:
    return MetricResult(name=name, status="not_measured", value=None, note=note)
