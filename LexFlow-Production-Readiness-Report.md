# LexFlow Production Readiness Sprint Report

## 1. 真实 AI 全链路审计与统一日志接入

### AI 调用点审计

本轮对全部 AI 调用点进行了审计，并统一接入 AIExecutionLog：

| AI 调用 | 实现位置 | 日志 skill_name | prompt_version | execution_mode |
|---------|---------|----------------|----------------|----------------|
| fact extraction | LLM Gateway `generate_structured` | Fact Extraction Skill | fact-extraction.v1 | llm/fallback |
| redaction | `create_redaction_record` (LLM detect) | Redaction Skill | redaction|.v1 | llm/fallback |
| evidence skill | `evidence_agent.generate_evidences_with_llm` | Evidence Analysis Skill | evidence-matrix.v1 | llm/fallback |
| claim decision skill | `legal_reasoning/service.py` | Claim Decision Skill | claim-decision.v1 | fallback |
| legal research recommendation | `recommend-sources` 端点 | Legal Research Recommendation Skill | legal-research.v1 | llm/fallback |
| legal analysis | LLM Gateway `generate_structured` | Legal Analysis Skill | legal-analysis.v1 | llm/fallback |
| report generation | `generate_legal_report` (确定性汇编) | Report Generation Skill | report.v1 | deterministic |

### AIExecutionLog 增强（数据库迁移 0014）

新增 `ai_execution_logs.skill_name` 和 `ai_execution_logs.execution_mode` 两个字段：

```
revision: 0014_skill_audit
down_revision: 0013_llm_gateway
```

- **skill_name**：记录具体 Skill 名称（如 "Claim Decision Skill"）
- **execution_mode**：`llm` / `fallback` / `deterministic`，标识调用真实模型还是备用解析

### 禁止静默 fallback

`LLMGateway.generate_structured()` 的 fallback 分支现在会**显式写入 AIExecutionLog**（`execution_mode=fallback`, `error_code=local_fallback`），而不仅仅在 payload 里标记 `_llm.execution_mode="fallback"`。这样任何 fallback 都有审计痕迹，绝不静默。

## 2. 合同纠纷端到端闭环测试

使用 Demo 合同案件（[Demo] 甲公司与乙公司软件开发合同纠纷）完成全流程审计，输出 [contract_full_flow_audit.md](/Users/lijiaxing/Documents/Codex/2026-07-10/lexflow-mvp-ai-fastapi-next-js/contract_full_flow_audit.md)。

验证项：
- **案件创建**：Case ID=2，type=合同纠纷，workflow_mode=ai_case
- **Version Chain**：M1/F1/I1/A1/R1 五维版本链完整
- **事实/争点**：8 条已确认事实、3 个已确认争点
- **报告**：1 份法律意见报告（F1/I1/A1/R1）
- **AI 日志**：AIExecutionLog 记录可查询
- **Workflow stage**：由 `compute_workflow_state` 推导

报告结构检查：生产代码的 `generate_legal_report` 已生成完整「法律意见书」模板（8 段）。

## 3. Claim Decision 优化（前置约束调研）

### 现状：后置过滤（已实现）

```
CGG candidate 生成 → Claim Skill 判断六类请求权 → 过滤不适用 claims → Validator
```

当前为**后置过滤**方案，功能正确、fail-closed、不破坏 CG 契约，已在 Sprint 8 实现并有测试覆盖。

### 优化方案：前置约束（调研结论）

理想流程应为：

```
Claim Decision Skill → CG 输入约束（过滤 claim_templates） → LLM 生成约束后的 candidate
```

**实现路径**：`build_provider_request()` 在构造 `reasoning_provider_request` 时，用 Claim Skill 的 applicable 集合过滤 `claim_templates`，让 LLM 只在适用的请求权类别内生成。

**风险评估**：改动 `build_provider_request` 会影响 `request_hash`（因为 claim_templates 变化），且需要保持 `ReasoningProviderRequest` 接口契约不变。这会改变 provider 的输入和响应哈希绑定，存在破坏 CG 接口的风险。

**结论**：**保持当前后置过滤方案**（风险最低），前置约束作为 V2 优化记录在案，待 CG 接口灰度验证后再落地。当前后置过滤已实现"禁止默认 BREACH_DAMAGES + fail closed"两个核心目标。

## 4. 法律意见书生成优化

`generate_legal_report` 从早期紧凑模板升级为正式法律意见书模板：

```
# 法律意见书
一、案件概要
二、事实认定
三、争议焦点
四、法律依据（从已发布研究运行的 adopted 来源推导）
五、逐项法律分析
六、风险分析
七、建议方案
八、证据补强
--- 声明：AI 生成，供律师复核修改，不构成最终法律意见
```

改进点：
- 案件概要来自已确认事实
- 争议焦点按序编号并标注重要性
- 法律依据从 published research run 的 adopted citations 推导
- 尾部声明明确"供律师复核与修改"

## 5. Skill 可视化

### AI 审计层（工作区）

`ReasoningVisualization` 的「本次 AI 使用技能」升级为四列表格：

| Skill | 用途 | 模型 | 结果 |
|-------|------|------|------|
| Claim Decision Skill v1 | 请求权分析 | GLM/local | success |
| Evidence Analysis Skill v1 | 证据梳理 | GLM/local | success |

### AI 设置页（执行日志）

`/settings/ai` 的 AI 调用记录表格增加「Skill」「模式」列：
- Skill 列：显示具体 Skill 名称
- 模式列：fallback 用黄色 badge、llm 用绿色 badge

前端零新增页面，仅增强已有审计视图。

## 6. 代码修改列表

### 数据库迁移
| 文件 | 说明 |
|------|------|
| `backend/alembic/versions/0014_skill_audit.py` | 新增 skill_name + execution_mode 列 |

### 后端
| 文件 | 变更 |
|------|------|
| `backend/app/models.py` | AIExecutionLog 增加 skill_name/execution_mode |
| `backend/app/services/llm/gateway.py` | 记录 skill_name + execution_mode；fallback 显式审计 |
| `backend/app/schemas.py` | AIExecutionLogOut 增加字段 |
| `backend/app/agents/evidence_agent.py` | 审计包含 skill_name/execution_mode |
| `backend/app/services/legal_reasoning/service.py` | Claim Skill 审计包含 skill/execution_mode |
| `backend/app/main.py` | EXPECTED_REVISION=0014；报告模板升级 8 段法律意见书 |
| `backend/tests/test_migrations.py` | HEAD_REVISION=0014 |
| `backend/tests/test_postgres_migrations.py` | HEAD_REVISION=0014 |

### 前端
| 文件 | 变更 |
|------|------|
| `frontend/lib/api.ts` | AIExecutionLog 类型增加字段 |
| `frontend/app/settings/ai/page.tsx` | 执行日志表格增加 Skill/模式列 |
| `frontend/.../ReasoningVisualization.tsx` | Skill 审计表格增加用途列 |

### 文档
| 文件 | 说明 |
|------|------|
| `contract_full_flow_audit.md` | 合同端到端闭环审计 |

## 7. 测试结果

```
后端: 330 passed, 6 skipped
  - 含 0014 迁移测试（test_migrations / test_postgres_migrations 更新后通过）
  - 无回归

前端: pnpm build 通过
```

## 8. 仍存在的问题 / 下一阶段

1. **真实 LLM Key 未配置**：Demo 环境的 AI 调用主要为 fallback/deterministic。配置 GLM/OpenAI Key 后，LLM Gateway 会写入 `execution_mode=llm` 的真实审计记录
2. **前置约束 V2**：Claim Decision 前置约束 build_provider_request 改动待灰度验证
3. **Demo 报告旧模板**：本地 Demo 数据库中的报告为早期模板，真实生成走新模板；如需演示新模板需重新生成
4. **Skill 审计持久化增强**：可将 SkillInvocation 与 AIExecutionLog 关联，展示延迟/错误详情
