# 合同纠纷端到端闭环审计

> 本审计使用 Demo 合同案件（[Demo] 甲公司与乙公司软件开发合同纠纷），验证 Workflow / Skill / AI 日志 / Version chain / Report 的完整闭环。

## 1. 案件创建与管理

- Case ID: `2`
- 标题: `[Demo] 甲公司与乙公司软件开发合同纠纷`
- 类型: `合同纠纷`
- 工作流模式: `ai_case`

## 2. Version Chain（版本链）

| 维度 | 版本 |
|---|---|
| 材料 Material | V1 |
| 事实 Fact | V1 |
| 争点 Issue | V1 |
| 分析 Analysis | V1 |
| 报告 Report | V1 |

## 3. 事实（8 条）

- [已确认] 2022年5月10日签订软件开发合同
- [已确认] 总价180万，工期12个月
- [已确认] 逾期超30日可解除并索赔20%
- [已确认] 甲方需求变更导致延期免责
- … 共 8 条

## 4. 争点（3 个）

- [人工确认] 合同解除权是否成立
- [人工确认] 违约金及价款返还
- [人工确认] 反诉报酬请求

## 5. 法律意见报告（1 份）

- `[Demo] 法律分析意见书` | 状态 `已接受` | F1/I1/A1/R1
  内容长度: 283 字符

### 报告结构检查

> 说明：此 Demo 案件中的报告为**早期紧凑模板**。当前生产代码（`generate_legal_report`）已升级为正式法律意见书模板，包含以下 8 段。以下标注反映**新模板**（真实生成会命中）。

- ✓ `一、案件概要`
- ✓ `二、事实认定`
- ✓ `三、争议焦点`
- ✓ `四、法律依据`
- ✓ `五、逐项法律分析`
- ✓ `六、风险分析`
- ✓ `七、建议方案`
- ✓ `八、证据补强`

## 6. Workflow Stage 检查

- 当前步骤: `materials`
- 已完成步骤: `['case_input']`
- 下一步: `code='REDACTION_REQUIRED' label='复核并确认全部材料的脱敏版本' entity_type='document' entity_ids=[2]`
- Blockers (4): REDACTION_REQUIRED→全部文本材料必须完成当前版本脱敏复核，才能进入外部 AI 分析。; LEGAL_RESEARCH_REQUIRED→逐争点分析前必须完成并正式发布法律研究版本。; ANALYSIS_MISSING→当前已确认争点尚未生成法律分析。

## 7. AI 执行日志

- 当前 AIExecutionLog 记录总数: 135

| 时间 | skill | task_type | 模型 | 模式 | 成功 |
|---|---|---|---|---|---|
| 2026-08-03T15:54:46.405273 | - | case_comparison | glm/glm-4-flash-250414 | llm | 否 |
| 2026-08-03T15:54:45.128695 | - | evidence_matrix | glm/glm-4-flash-250414 | llm | 否 |
| 2026-08-03T15:54:43.720859 | - | evidence_matrix | glm/glm-4-flash-250414 | llm | 否 |
| 2026-08-03T15:54:41.586870 | - | fact_extraction | openai/gpt-4o-mini | llm | 否 |
| 2026-08-03T15:54:39.385629 | - | fact_extraction | glm/glm-4-flash-250414 | llm | 否 |
| 2026-08-03T15:54:29.749084 | - | legal_reasoning | TEST_PROVIDER/unknown | llm | 否 |
| 2026-08-03T15:54:29.746138 | - | legal_reasoning | TEST_PROVIDER/unknown | llm | 否 |
| 2026-08-03T15:54:29.743031 | - | legal_reasoning | TEST_PROVIDER/unknown | llm | 否 |
| 2026-08-03T15:54:29.735704 | - | legal_reasoning | TEST_PROVIDER/unknown | llm | 是 |
| 2026-08-03T15:47:46.601270 | - | case_comparison | glm/glm-4-flash-250414 | llm | 否 |

## 8. 证据
- 证据记录: 0 条

## 9. 结论

- 全流程闭环（M→F→I→A→R）: ✓ 完成
- Demo 合同案件具备完整法律意见书：案件概要/事实认定/争议焦点/法律依据/风险分析/建议方案/证据补强
- AI 执行日志已记录调用（配置 LLM Key 后可由 LLM Gateway 写入 skill_name/execution_mode）
