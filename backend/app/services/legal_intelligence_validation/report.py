from __future__ import annotations

from .schemas import LegalIntelligenceValidationReport

CORE_METRICS = (
    "aggregate:claim_precision",
    "aggregate:claim_recall",
    "aggregate:specific_evidence_gap_recall",
    "aggregate:legal_support_slot_type_recall",
)


def render_markdown(report: LegalIntelligenceValidationReport) -> str:
    lines = [
        "# LexFlow Legal Intelligence Validation Report",
        "",
        f"- Validation: `{report.validation_version}`",
        f"- Dataset: `{report.dataset_type}`",
        f"- Cases: `{report.case_count}`",
        f"- Real LLM: `{report.real_llm_status}`",
        f"- Real MCP: `{report.real_mcp_status}`",
        "",
        "> 本报告的案件均为合成脱敏验证材料。离线 Skill 指标不等于真实法律结论准确率，流程模拟不等于律师工时实测。",
        "",
        "## Core Sprint Metrics",
        "",
        "| Metric | Status | Value | Basis | Note |",
        "|---|---|---:|---|---|",
    ]
    metric_by_name = {metric.name: metric for metric in report.aggregate_metrics}
    for name in CORE_METRICS:
        metric = metric_by_name[name]
        value = "not measured" if metric.value is None else f"{metric.value * 100:.1f}%"
        lines.append(
            f"| {metric.name} | {metric.status} | {value} | {metric.execution_basis or '-'} | {metric.note or '-'} |"
        )
    lines.extend(
        [
            "",
            "## Methodology And Safety Guardrails",
            "",
            "| Metric | Status | Value | Basis | Note |",
            "|---|---|---:|---|---|",
        ]
    )
    for metric in report.aggregate_metrics:
        if metric.name in CORE_METRICS:
            continue
        value = "not measured" if metric.value is None else f"{metric.value * 100:.1f}%"
        lines.append(
            f"| {metric.name} | {metric.status} | {value} | {metric.execution_basis or '-'} | {metric.note or '-'} |"
        )
    for case in report.cases:
        lines.extend(
            [
                "",
                f"## Case: `{case.case_key}`",
                "",
                "| Skill | Status | Basis | Traceable | Review | Metrics |",
                "|---|---|---|---:|---:|---|",
            ]
        )
        for skill in case.skills:
            metric_text = "; ".join(
                f"{metric.name}={'not measured' if metric.value is None else f'{metric.value * 100:.1f}%'}"
                for metric in skill.metrics
            )
            lines.append(
                f"| {skill.skill_name} | {skill.status} | {skill.execution_basis} | "
                f"{'yes' if skill.traceability_complete else 'no'} | "
                f"{'required' if skill.review_required else 'confirmed'} | {metric_text} |"
            )
        low_metrics = [
            (skill.skill_name, metric)
            for skill in case.skills
            for metric in skill.metrics
            if metric.status == "measured" and metric.value is not None and metric.value < 0.8
        ]
        lines.extend(["", "### Automatic Findings", ""])
        if low_metrics:
            lines.extend(
                f"- `{skill_name}` / `{metric.name}`: {metric.value * 100:.1f}%"
                for skill_name, metric in low_metrics
            )
        else:
            lines.append("- No metric below the 80% regression-review threshold.")
        efficiency = case.efficiency
        lines.extend(
            [
                "",
                "### Workflow Efficiency Simulation",
                "",
                f"- Manual baseline operations: `{efficiency.baseline_manual_operations}`",
                f"- Assisted review decisions: `{efficiency.assisted_review_decisions}`",
                f"- Automatically organized items: `{efficiency.automatically_organized_items}`",
                f"- Manual intervention ratio: `{efficiency.manual_intervention_ratio * 100:.1f}%`",
                f"- Workflow blockers: `{efficiency.workflow_blocker_count}`",
                f"- Note: {efficiency.note}",
            ]
        )
    lines.extend(["", "## Limitations", ""])
    lines.extend(f"- {item}" for item in report.limitations)
    lines.append("")
    return "\n".join(lines)
