# LexFlow Legal Methodology Hardening Report

日期：2026-08-06
范围：Skill Runtime、法律方法论审查、证据链、劳动领域 Skill、报告形成前质量审查
部署：本 Sprint 未进行线上部署

## 1. 交付结论

本轮将 Skill 从“可以被调用的代码模块”收紧为“有执行策略、有输入输出摘要、有复核边界、可写入审计的法律方法论单元”。现有 Workflow、Controlled Generation、Validator、版本链、LLM Gateway 和 MCP 数据边界均保留。

后端全量测试结果为 `409 passed, 6 skipped`，前端生产构建通过，数据库本地迁移已从 `0015_legal_research_intelligence` 升级到 `0016_skill_execution_policy_audit`。

## 2. Skill Runtime 架构变化

新增 `backend/app/skills/runtime/`：

- `SkillExecutionPolicy`：统一声明 `allow_fallback`、`fallback_mode`、`require_llm`、`failure_behavior`。
- `SkillRuntime`：统一执行入口，可绑定案件和数据库事务。
- `SkillUnavailableError`：能力未注册时显式失败。
- Skill 审计写入：记录 Skill 名称、版本、执行模式、输入摘要、输出摘要、复核状态和错误码。

`BaseSkill.execute()` 现在统一返回 `SkillExecutionResult`，并为成功和失败结果生成稳定 SHA-256 摘要。模型输出不会自动变成“已确认”，默认保持 `pending_review`；确定性整理保持 `deterministic` 和 `pending_review`。

### 策略表

| Skill/能力 | LLM要求 | Fallback | 失败行为 | 律师边界 |
|---|---:|---:|---|---|
| Claim Decision | 是 | 禁止 | fail closed | 未完成请求权判断不得进入受控推理 |
| Evidence Analysis | 否 | 允许 deterministic review-only | return pending review | 只提供证据链整理和缺口提示 |
| Case Comparison | 是 | 禁止 | fail closed | 真实类案服务失败不生成替代推荐 |
| Legal Support Planning | 否 | 允许确定性规划 | return pending review | 规划检索问题，不创造法源 |
| Norm Validation | 否 | 允许边界风险检查 | return pending review | 不替代 Citation Validator，不作最终适用判断 |
| Labor Skills | 否 | 允许审查清单 | return pending review | 只输出因素、风险和材料缺口 |
| Legal Analysis Quality Review | 否 | 允许审查清单 | return pending review | 不生成新的法律意见 |

生产环境仍由 `ALLOW_LOCAL_AI_FALLBACK=false` 触发严格策略：要求真实 LLM 的 Skill 遇到模型缺失、超时、结构化校验失败或确定性结果时直接失败关闭。

## 3. 新增和升级的法律方法论能力

### 3.1 证据分析 Skill

`EvidenceAnalysisSkillV1` 的矩阵从“事实—证据—强弱”升级为：

```text
请求权
→ 构成要件
→ 待证事实
→ 举证责任
→ 证据
→ 证明力
→ 缺口
→ 补强行动
```

每个证据关联还包含：

- `direction`：supporting / opposing / neutral / uncertain
- `state`：original / copy / screenshot / to_collect / preservation_needed
- `authenticity_risk`、`legality_risk`、`relevance_risk`
- `probative_value`

输出只能引用输入中的证据标识；缺少的材料只能作为 `to_collect`/补强行动，不能伪装成已有证据。确定性路径明确标记“初步证明风险，需律师复核”。

### 3.2 Legal Norm Validation Skill

新增 `legal_norm_validation_skill_v1`，用于检查已验证法规来源的适用边界：

- 时间及修订/废止风险
- 地域范围
- 主体范围
- 程序阶段
- 特别法优先等冲突风险

该 Skill 不搜索法规、不新增来源、不改写条文，也不输出“本案应适用某法”。它与现有 Citation Validator 分工：前者做来源形式/结构验证，新增 Skill 做案件适用风险整理，最终判断仍由律师确认。

支持通过 LLM Gateway 对传入来源进行结构化风险检查；LLM 只能覆盖传入的来源 ID，不能跨来源扩展。

### 3.3 劳动领域 Skill

两个原先的 `not_implemented` 占位已变为可运行的审查单元：

- `employment_relationship_skill_v1`：主体、管理控制、工作内容、报酬支付、工作时间、社会保险、从属性七类因素。
- `labor_termination_analysis_skill_v1`：解除事由、制度依据、事实依据、通知程序、工会程序、救济后果六类检查。

它们输出 `supporting/uncertain/missing` 因素、缺失材料和风险提示，不直接输出“劳动关系成立”或“解除合法”。

### 3.4 法律分析质量审查 Skill

新增 `legal_analysis_quality_review_skill_v1`，接入意见书形成前的现有报告函数。它检查：

- 法源覆盖
- 争点/事实对应
- 对方最强抗辩
- 当前薄弱点
- 下一步行动

结果写入报告元数据和 Skill 审计层，不绕过报告审核或发布条件，不新增独立页面。

## 4. Claim Decision 与 Controlled Generation

Claim Decision 已通过 `SkillRuntime` 进入现有 `run_claim_filter()`，并由 `LegalReasoningService` 传递同一数据库事务：

```text
案件事实 + 请求目标
→ Claim Decision Skill
→ 请求权筛选
→ Controlled Generation
→ 既有 Candidate Builder/Validator
```

本轮没有修改 Controlled Generation 的核心协议和 Validator。任何 Claim Skill 基础设施异常现在均 fail closed，不能继续使用未约束候选；这会阻止历史上的默认 `BREACH_DAMAGES` 重新进入推理。

## 5. 审计与数据库变化

新增迁移：

`backend/alembic/versions/0016_skill_execution_policy_audit.py`

在 `ai_execution_logs` 增加：

- `skill_version`
- `input_digest`
- `output_digest`
- `review_status`

现有字段继续保留：`skill_name`、`prompt_version`、`provider`、`model`、`execution_mode`、`success/error_code`、延迟和 token 统计。

Router 遇到未注册 Skill 时不再静默跳过；绑定数据库时会写入 `execution_mode=unavailable`、`error_code=not_registered`、`review_status=unavailable`，随后抛出 `SkillUnavailableError`。

## 6. 修改文件

主要变更：

- `backend/app/skills/runtime/__init__.py`
- `backend/app/skills/runtime/policy.py`
- `backend/app/skills/runtime/runtime.py`
- `backend/app/skills/runtime/audit.py`
- `backend/app/skills/base.py`
- `backend/app/skills/router.py`
- `backend/app/skills/litigation/evidence_analysis_v1.py`
- `backend/app/skills/litigation/case_comparison_v1.py`
- `backend/app/skills/litigation/claim_analysis_v1.py`
- `backend/app/skills/litigation/quality_review_v1.py`
- `backend/app/skills/legal_research/norm_validation_v1.py`
- `backend/app/skills/legal_research/legal_support_planning_v1.py`
- `backend/app/skills/labor/employment_relationship_v1.py`
- `backend/app/skills/labor/termination_analysis_v1.py`
- `backend/app/services/legal_reasoning/claim_integration.py`
- `backend/app/services/legal_reasoning/service.py`
- `backend/app/services/legal_research/service.py`
- `backend/app/agents/evidence_agent.py`
- `backend/app/main.py`
- `backend/app/models.py`
- `backend/app/schemas.py`
- `backend/alembic/versions/0016_skill_execution_policy_audit.py`

测试：

- `backend/tests/test_skill_methodology_hardening.py`
- `backend/tests/test_skill_architecture.py` 相关兼容调整
- `backend/tests/test_migrations.py`
- `backend/tests/test_postgres_migrations.py`

## 7. 测试与验证

- 后端全量：`409 passed, 6 skipped`
- 新增方法论专项：`45 passed`
- 前端：`next build` 通过，13 个路由完成生成/构建
- 数据库：本地 `alembic upgrade head` 通过，审计表 9 项关键字段存在
- Python：`compileall` 通过，使用临时 pycache 路径避免系统缓存权限干扰
- `git diff --check`：通过

跳过项主要是需要外部 PostgreSQL 或真实联网 provider 的既有集成测试；本轮未伪造在线 LLM 或北大法宝网络成功结果。

## 8. 真实能力与待验证边界

已实现的真实代码边界：

- 真实 LLM 仍只能通过现有 `LLMGateway` 调用。
- 真实法规/类案来源仍来自现有 MCP/provider 和 Validator。
- LLM 排序/审查只能使用传入的候选来源。
- 所有 Skill 结果都有执行模式和律师复核状态。
- Claim Skill 失败不会生成未经约束的 Controlled Generation 结果。

仍需联网环境单独验证：

- 使用实际 DeepSeek/GLM API Key 的 Claim、证据、规范适用性和报告链路。
- 使用真实北大法宝 MCP 返回候选法规及类案，并验证 LLM 只在候选集合内排序/分析。
- Render PostgreSQL 从 0001 到 0016 的升级与生产日志。

当前本地测试没有把 fake provider 或 deterministic review-only 结果宣称为真实法律结论；这些结果必须保持“待复核/演示或离线整理”标识。

## 9. 下一阶段建议

1. 在 Render/PostgreSQL 环境先执行 `alembic upgrade head`，确认 revision 为 `0016_skill_execution_policy_audit`。
2. 配置真实 LLM 后以 `ALLOW_LOCAL_AI_FALLBACK=false` 做一次劳动争议和合同纠纷冒烟。
3. 配置北大法宝 MCP 后，以真实返回的法规/类案候选做端到端验收，重点核验候选 ID 覆盖、Validator、LLM 排序和律师采用版本链。
4. 再考虑把质量审查的结构化摘要放入现有审查层；本轮刻意没有新增 UI 页面或扩大 Workflow。
