# LexFlow Skill Runtime Integration Sprint Report

## 1. Skill 架构变化

### 从「代码框架」到「运行系统」

本轮将 Skill Architecture 从静态的注册表/路由升级为实际驱动案件分析流程的能力层：

| 维度 | Sprint 7（框架） | 本轮（运行系统） |
|------|----------------|----------------|
| Skill 注册 | 4 个 Skill | 6 个 Skill（新增 2 个劳动） |
| Skill Metadata | name/version/category/description | 增加 domain/input/output/risk_level |
| Claim Skill | 独立执行，不影响 CG | **深度接入 Controlled Generation 管线** |
| Evidence Skill | 前端组件 | **LLM 驱动 + 版本化 + AI 执行日志** |
| AI 审计层 | 只显示 Skill 名称+版本 | 显示 Skill/模型/Prompt/结果 四列 |

### Skill Metadata 升级

每个 Skill 现在携带：
```
name, version, category, description, methodology_source,
prompt_version, validator,
domain,          # litigation/contract/labor/construction/criminal
input_schema,    # 输入契约
output_schema,   # 输出契约
risk_level       # low/medium/high
```

## 2. Claim Decision 接入 Controlled Generation（最高优先级）

### 问题

之前 Claim Skill 只是独立存在，返回 metadata，不真正影响法律推理。GLM 在 CG 中仍会默认选择 `BREACH_DAMAGES`。

### 方案

新增 `claim_integration.py`，建立 CG claim type 与六类请求权的映射，并在 `LegalReasoningService._generate()` 中 candidate 生成后、validator 校验前插入 **Claim 过滤门控**：

```
案件事实 + 请求目标
      ↓
Claim Decision Skill（六类逐项判断）
      ↓
六类请求权 applicable 集合
      ↓
过滤 CG candidate 中不适用类别的 claims
      ↓
validate_contract_reasoning（保留 Validator 不弱化）
      ↓
持久化 snapshot + 审计元数据
```

### 映射表

| CG claim type | 六类请求权类别 |
|---------------|--------------|
| PAYMENT_OBLIGATION, SPECIFIC_PERFORMANCE | performance |
| BREACH_DAMAGES, LIQUIDATED_DAMAGES | breach_damages |
| TERMINATION_FOR_BREACH | termination |
| RESTITUTION_AFTER_TERMINATION | restitution |

### 关键约束

- **禁止 BREACH_DAMAGES 默认兜底**：`breach_damages` 类别仅在请求目标明确含"赔偿/违约金/损失"时才 applicable，否则该 CG claim 被过滤掉
- **Fail closed**：过滤后若某 claim 的 claim_key 不在 kept 集合，其关联的 fact_links 和 issue_nodes 一并移除
- **不修改 Benchmark scorer / Validator**：Validator 仍执行全量框架校验，只是在过滤后的 candidate 上运行
- **容错**：Claim Skill 是 best-effort 门控，其异常不会阻断 CG
- **审计**：将 Claim Skill 调用写入 AIExecutionLog（`task_type=claim_decision_skill`, `prompt_version=claim-decision.v1`）

### 验证结果（测试通过）

- 请求"确认合同解除"（无赔偿）→ `BREACH_DAMAGES` 被过滤，`TERMINATION_FOR_BREACH` 保留
- 请求"支付违约金及赔偿损失" → `BREACH_DAMAGES` 保留
- 过滤后相关节点保留、孤立节点移除
- 所有 6 个 CG claim type 都有映射

## 3. Evidence Skill 接入真实流程

### 升级

`evidence_agent.py` 从纯关键字 fallback 升级为 **LLM Gateway 驱动 + fallback**：

- 优先调用 LLM Gateway 生成结构化证据清单（name/category/fact_to_prove/strength/notes）
- 输出**版本化**：`EVIDENCE_SKILL_VERSION = "evidence-matrix.v1"`, `EVIDENCE_AGENT_VERSION`
- **写入 AI 执行日志**：`task_type=evidence_analysis_skill`, `prompt_version=evidence-matrix.v1`
- LLM 失败/空结果时回退到确定性关键字生成
- `run_evidence` 端点已切换到 LLM 版本，log_event 记录 skill 元数据

## 4. AI 审计变化

前端 `ReasoningVisualization`（AIAuditLayer 内）的「本次 AI 使用技能」区块升级为四列表格：

| Skill | 模型 | Prompt | 结果 |
|-------|------|--------|------|
| Claim Decision Skill v1 | GLM/local | claim-decision.v1 | success |
| Evidence Analysis Skill v1 | GLM/local | evidence-matrix.v1 | success |

展示了"AI 在哪里参与"，让律师了解技能、模型、提示版本和调用结果。前端零新增页面。

## 5. 劳动领域准备

新增两个 Skill 骨架（framework + prompt + schema + registry），不完整开发，不影响合同流程：

- `labor/employment_relationship@v1`：劳动关系认定框架
- `labor/termination_analysis@v1`：劳动解除/终止框架

两者均显式返回 `not_implemented`，绝不编造法律结论。

## 6. 代码修改列表

### 新增文件
| 文件 | 作用 |
|------|------|
| `backend/app/services/legal_reasoning/claim_integration.py` | Claim Skill × CG 映射与过滤 |
| `backend/app/skills/labor/employment_relationship_v1.py` | 劳动关系 Skill 骨架 |
| `backend/app/skills/labor/termination_analysis_v1.py` | 劳动解除 Skill 骨架 |
| `backend/tests/test_claim_cg_integration.py` | CG 集成测试（4 项） |

### 修改文件
| 文件 | 变更 |
|------|------|
| `backend/app/skills/base.py` | SkillMetadata 增加 domain/input/output/risk_level；describe() 输出扩展字段 |
| `backend/app/skills/litigation/*_v1.py` | 各 Skill metadata 补充扩展字段 |
| `backend/app/skills/_build.py` | 注册 2 个劳动 Skill |
| `backend/app/services/legal_reasoning/service.py` | `_generate()` 插入 Claim 过滤门控 + meta 审计 + AI 执行日志 |
| `backend/app/agents/evidence_agent.py` | LLM 驱动 + 版本化 + AI 日志 |
| `backend/app/main.py` | run_evidence 切换到 LLM Evidence Skill |
| `frontend/.../ReasoningVisualization.tsx` | Skill 审计表格（Skill/模型/Prompt/结果） |

## 7. 测试结果

```
后端: 330 passed, 6 skipped
  - 313 既有测试（无回归）
  - 13 Skill 架构测试
  - 4 项新增 CG 集成测试

前端: pnpm build 通过
```

## 8. 下一阶段规划

1. **真实 LLM 接入**：配置 GLM/OpenAI Key 后，Claim/Evidence Skill 从 fallback 切换到真实 LLM 输出
2. **Claim 审计持久化**：将六类请求权决策持久化到数据库，支持律师修改后重跑
3. **劳动 Skill 完整开发**：实现劳动关系认定和解除分析的完整 pipeline
4. **跨域扩展**：按 domain 字段扩展 construction/criminal Skill
5. **Skill metadata 端点**：暴露 `/skills` API 供管理/审计界面查询
6. **前端 Skill 审计**：展示本次推理实际调用的 Skill 调用记录（含 latency/error）
