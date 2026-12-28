from __future__ import annotations

import json

from .schemas import BenchmarkAggregate, BenchmarkReport


def render_markdown(report: BenchmarkReport) -> str:
    title = (
        "# Contract Reasoning Real Model Evaluation Report"
        if report.execution_mode == "real_provider"
        else "# Contract Reasoning Benchmark Report"
    )
    evaluation_status = _evaluation_status(report)
    lines = [
        title,
        "",
        f"- Benchmark: `{report.benchmark_version}`",
        f"- Provider: `{report.provider}`",
        f"- Model: `{report.model or 'not-reported'}`",
        f"- Prompt: `{report.prompt_version or 'not-reported'}`",
        f"- Execution mode: `{report.execution_mode}`",
        f"- Evaluation status: `{evaluation_status}`",
        f"- Measurement: `{report.measurement_status}`",
        f"- Structural validity: `{report.structural_validity_status}`",
        f"- Quality metrics: `{report.quality_metrics_status}`",
        "",
    ]
    if evaluation_status == "infrastructure_failed":
        lines.extend(
            [
                "> **Model quality was not evaluated.** Every case failed before a valid provider response was received. The zero-valued metric fields below are non-scorable placeholders, not model scores.",
                "",
            ]
        )
    elif evaluation_status == "partial":
        lines.extend(
            [
                "> The evaluation is partial. Failed cases remain visible, but aggregate values must be interpreted together with the valid-case count.",
                "",
            ]
        )
    lines.extend(
        [
            "## Execution Environment",
            "",
            f"- Fingerprint: `{report.environment_fingerprint.fingerprint_sha256}`",
            f"- Fingerprint schema: `{report.environment_fingerprint.fingerprint_version}`",
            f"- Python: `{report.environment_fingerprint.python_implementation} {report.environment_fingerprint.python_version}`",
            f"- OS: `{report.environment_fingerprint.operating_system} {report.environment_fingerprint.operating_system_release}`",
            f"- Machine: `{report.environment_fingerprint.machine}`",
            f"- Pydantic: `{report.environment_fingerprint.pydantic_version}`",
            f"- Case set: `{report.environment_fingerprint.case_set_sha256}` ({report.environment_fingerprint.case_count} cases)",
            "",
        ]
    )
    lines.extend(
        [
            "## Overall",
            "",
            _table_header(),
            _aggregate_row("All", report.overall, report),
            "",
            "> The following scores are automated benchmark results. They are not human legal opinions.",
        ]
    )
    lines.extend(["", "## Categories", "", _table_header()])
    lines.extend(
        _aggregate_row(category, aggregate, report)
        for category, aggregate in sorted(report.by_category.items())
    )
    lines.extend(
        [
            "",
            "## Claim-Type Scores",
            "",
            "| Claim type | Expected | Predicted | Matched | Precision | Recall | F1 | Elements | Fact F1 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for claim_type, score in sorted(report.by_claim_type.items()):
        predicted = (
            str(score.predicted_case_count)
            if report.quality_metrics_status == "measured"
            else "not measured"
        )
        matched = (
            str(score.matched_case_count)
            if report.quality_metrics_status == "measured"
            else "not measured"
        )
        lines.append(
            f"| {claim_type} | {score.expected_case_count} | {predicted} | "
            f"{matched} | {_quality_metric(report, score.precision)} | {_quality_metric(report, score.recall)} | "
            f"{_quality_metric(report, score.f1)} | {_quality_metric(report, score.element_completeness)} | "
            f"{_quality_metric(report, score.fact_match_f1)} |"
        )
    lines.extend(
        [
            "",
            "## Case Results",
            "",
            "| Case | Valid | Classification | Claim F1 | Elements | Fact F1 | Issues | Modification proxy | Latency ms |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for score in report.scores:
        valid = (
            "yes"
            if score.valid
            else ("not measured" if report.structural_validity_status != "measured" else "no")
        )
        lines.append(
            f"| {score.case_key} | {valid} | {_quality_metric(report, score.classification_accuracy)} | "
            f"{_quality_metric(report, score.claim_f1)} | {_quality_metric(report, score.element_completeness)} | "
            f"{_quality_metric(report, score.fact_match_f1)} | {_quality_metric(report, score.issue_quality)} | "
            f"{_quality_metric(report, score.lawyer_modification_rate_proxy)} | {score.latency_ms} |"
        )
    lines.extend(
        [
            "",
            "## Automated Failure Analysis",
            "",
            "| Case | Automatic finding |",
            "|---|---|",
        ]
    )
    failures = [(score.case_key, _failure_reason(score)) for score in report.scores]
    failures = [(case_key, reason) for case_key, reason in failures if reason]
    if failures:
        lines.extend(f"| {case_key} | {reason} |" for case_key, reason in failures)
    else:
        lines.append("| None | No automatic threshold failure was detected. |")
    lines.extend(
        [
            "",
            "## Human Legal Evaluation",
            "",
            "Status: **Not performed by the automated runner.**",
            "",
            "A qualified lawyer must use the separate human review template. Human conclusions must not be inferred from automatic scores.",
        ]
    )
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {limitation}" for limitation in report.limitations)
    lines.append("")
    return "\n".join(lines)


def _table_header() -> str:
    return (
        "| Scope | Cases | Valid | Classification | Claim F1 | Elements | Fact F1 | Issues | Modification proxy |\n"
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|"
    )


def _aggregate_row(label: str, aggregate: BenchmarkAggregate, report: BenchmarkReport) -> str:
    valid = (
        str(aggregate.valid_case_count)
        if report.structural_validity_status == "measured"
        else "not measured"
    )
    return (
        f"| {label} | {aggregate.case_count} | {valid} | "
        f"{_quality_metric(report, aggregate.classification_accuracy)} | {_quality_metric(report, aggregate.claim_f1)} | "
        f"{_quality_metric(report, aggregate.element_completeness)} | {_quality_metric(report, aggregate.fact_match_f1)} | "
        f"{_quality_metric(report, aggregate.issue_quality)} | {_quality_metric(report, aggregate.lawyer_modification_rate_proxy)} |"
    )


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _quality_metric(report: BenchmarkReport, value: float) -> str:
    if report.quality_metrics_status == "measured":
        return _pct(value)
    return report.quality_metrics_status.replace("_", " ")


def _failure_reason(score) -> str:
    if not score.valid:
        details = score.error_details
        diagnostic_values = {
            "failure_category": score.failure_category,
            **details,
        }
        if isinstance(diagnostic_values.get("builder_details"), dict):
            diagnostic_values["builder_details"] = json.dumps(
                diagnostic_values["builder_details"],
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
        diagnostic = ", ".join(
            f"{key}={diagnostic_values[key]}"
            for key in (
                "failure_category",
                "validation_stage",
                "path",
                "rule",
                "builder_details",
                "error_type",
                "remote_status",
            )
            if diagnostic_values.get(key) is not None
        )
        suffix = f" ({diagnostic})" if diagnostic else ""
        return f"case not scorable: {score.error_code or 'unknown'}{suffix}"
    reasons: list[str] = []
    if score.claim_f1 < 0.8:
        reasons.append(f"claim F1 {_pct(score.claim_f1)}")
    if score.element_completeness < 0.8:
        reasons.append(f"element completeness {_pct(score.element_completeness)}")
    if score.fact_match_f1 < 0.8:
        reasons.append(f"fact F1 {_pct(score.fact_match_f1)}")
    if score.issue_quality < 0.8:
        reasons.append(f"issue quality {_pct(score.issue_quality)}")
    return "; ".join(reasons)


def _evaluation_status(report: BenchmarkReport) -> str:
    if report.measurement_status == "infrastructure_failed":
        return "infrastructure_failed"
    valid_count = report.overall.valid_case_count
    if valid_count == report.overall.case_count:
        return "completed"
    if valid_count > 0:
        return "partial"
    return "model_output_failed"
