# LexFlow Legal Intelligence Validation Report

- Validation: `legal-intelligence-validation.v1`
- Dataset: `synthetic_deidentified`
- Cases: `10`
- Real LLM: `not_measured`
- Real MCP: `not_measured`

> 本报告的案件均为合成脱敏验证材料。离线 Skill 指标不等于真实法律结论准确率，流程模拟不等于律师工时实测。

## Core Sprint Metrics

| Metric | Status | Value | Basis | Note |
|---|---|---:|---|---|
| aggregate:claim_precision | measured | 96.7% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| aggregate:claim_recall | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| aggregate:specific_evidence_gap_recall | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| aggregate:legal_support_slot_type_recall | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |

## Methodology And Safety Guardrails

| Metric | Status | Value | Basis | Note |
|---|---|---:|---|---|
| skill_traceability_completeness | measured | 100.0% | reference_validation | - |
| aggregate:domain_framework_selected | measured | 100.0% | reference_validation | 跨合成脱敏案件宏平均。 |
| aggregate:employment_factor_coverage | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| aggregate:evidence_requirement_field_coverage | measured | 100.0% | reference_validation | 跨合成脱敏案件宏平均。 |
| aggregate:evidence_source_confinement | measured | 100.0% | reference_validation | 跨合成脱敏案件宏平均。 |
| aggregate:evidence_three_properties_coverage | measured | 80.0% | reference_validation | 跨合成脱敏案件宏平均。 |
| aggregate:issue_plan_coverage | measured | 100.0% | reference_validation | 跨合成脱敏案件宏平均。 |
| aggregate:norm_risk_recall | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| aggregate:norm_source_boundary_coverage | measured | 100.0% | reference_validation | 跨合成脱敏案件宏平均。 |
| aggregate:quality_review_dimension_coverage | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| aggregate:termination_check_coverage | measured | 100.0% | deterministic_review_only | 跨合成脱敏案件宏平均。 |
| real_llm_skill_quality | not_measured | not measured | - | 需要显式联网运行和独立人工金标准评审。 |
| real_mcp_retrieval_quality | not_measured | not measured | - | 本数据集不包含或伪造真实裁判案例，未调用北大法宝 MCP。 |
| observed_lawyer_time_saving | not_measured | not measured | - | 尚未开展执业律师计时可用性研究。 |

## Case: `labor-relationship-oral-termination`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| employment_relationship_skill_v1 | measured | deterministic_review_only | yes | required | employment_factor_coverage=100.0% |
| labor_termination_analysis_skill_v1 | measured | deterministic_review_only | yes | required | termination_check_coverage=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `60`
- Assisted review decisions: `7`
- Automatically organized items: `34`
- Manual intervention ratio: `11.7%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `software-delay-termination-refund`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=66.7%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- `claim_analysis_skill_v1` / `claim_precision`: 66.7%

### Workflow Efficiency Simulation

- Manual baseline operations: `51`
- Assisted review decisions: `5`
- Automatically organized items: `33`
- Manual intervention ratio: `9.8%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `construction-payment-evidence-gap`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `43`
- Assisted review decisions: `5`
- Automatically organized items: `33`
- Manual intervention ratio: `11.6%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `contract-sale-unpaid-price`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `30`
- Assisted review decisions: `5`
- Automatically organized items: `27`
- Manual intervention ratio: `16.7%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `contract-liquidated-damages`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `27`
- Assisted review decisions: `5`
- Automatically organized items: `27`
- Manual intervention ratio: `18.5%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `labor-unpaid-wages-social-insurance`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| employment_relationship_skill_v1 | measured | deterministic_review_only | yes | required | employment_factor_coverage=100.0% |
| labor_termination_analysis_skill_v1 | measured | deterministic_review_only | yes | required | termination_check_coverage=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `43`
- Assisted review decisions: `7`
- Automatically organized items: `29`
- Manual intervention ratio: `16.3%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `labor-reinstatement-performance`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| employment_relationship_skill_v1 | measured | deterministic_review_only | yes | required | employment_factor_coverage=100.0% |
| labor_termination_analysis_skill_v1 | measured | deterministic_review_only | yes | required | termination_check_coverage=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `43`
- Assisted review decisions: `7`
- Automatically organized items: `29`
- Manual intervention ratio: `16.3%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `construction-quality-repair`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=100.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- No metric below the 80% regression-review threshold.

### Workflow Efficiency Simulation

- Manual baseline operations: `27`
- Assisted review decisions: `5`
- Automatically organized items: `27`
- Manual intervention ratio: `18.5%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `other-tort-property-damage`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=0.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- `evidence_analysis_skill_v1` / `evidence_three_properties_coverage`: 0.0%

### Workflow Efficiency Simulation

- Manual baseline operations: `27`
- Assisted review decisions: `5`
- Automatically organized items: `27`
- Manual intervention ratio: `18.5%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Case: `other-property-confirmation`

| Skill | Status | Basis | Traceable | Review | Metrics |
|---|---|---|---:|---:|---|
| claim_analysis_skill_v1 | measured | deterministic_review_only | yes | required | claim_recall=100.0%; claim_precision=100.0%; domain_framework_selected=100.0% |
| legal_support_planning_skill_v1 | measured | deterministic_review_only | yes | required | legal_support_slot_type_recall=100.0%; issue_plan_coverage=100.0% |
| evidence_analysis_skill_v1 | measured | deterministic_review_only | yes | required | evidence_source_confinement=100.0%; specific_evidence_gap_recall=100.0%; evidence_requirement_field_coverage=100.0%; evidence_three_properties_coverage=0.0% |
| legal_norm_validation_skill_v1 | measured | deterministic_review_only | yes | required | norm_source_boundary_coverage=100.0%; norm_risk_recall=100.0% |
| legal_analysis_quality_review_skill_v1 | measured | deterministic_review_only | yes | required | quality_review_dimension_coverage=100.0% |

### Automatic Findings

- `evidence_analysis_skill_v1` / `evidence_three_properties_coverage`: 0.0%

### Workflow Efficiency Simulation

- Manual baseline operations: `25`
- Assisted review decisions: `5`
- Automatically organized items: `25`
- Manual intervention ratio: `20.0%`
- Workflow blockers: `0`
- Note: 由固定流程操作模型计算；未测量律师工时，不代表真实用户研究中的效率提升。

## Limitations

- 全部案件均为合成脱敏验证材料，不是真实法院案件或裁判结果。
- 离线指标验证方法覆盖、输入边界和审计契约，不代表模型法律判断准确率。
- 效率对比是固定流程操作模拟，不是律师工时、满意度或生产率实测。
- 真实 LLM、法规 MCP 和类案 MCP 的召回、排序与内容质量未在本次离线运行中测量。
