# LexFlow Skill Architecture Sprint Report

## 1. 当前架构分析

### 已有能力（本 Sprint 前的隐含 Skill）

通过代码审计，LexFlow 在进入本 Sprint 前已经具备以下「隐含 Skill」，但它们均为硬编码 service，而不是可管理的 Skill 对象：

| 能力 | 后端位置 | 现状 |
|------|---------|------|
| 事实提取 Fact Extraction | `p1_workflow.py` | 硬编码 LLM 调用 |
| 脱敏 Redaction | `services/redaction.py` + `redaction_gateway.py` | 规则 + LLM 语义 |
| 争点识别 Issue Identification | `p1_workflow.py` | 硬编码 LLM 调用 |
| 法律研究 Legal Research | `services/legal_research/` | MCP + service |
| 法律分析 Legal Analysis | `p1_workflow.py` | 硬编码 LLM 调用 |
| 报告生成 Report Generation | `main.py` | 确定性汇总 |
| 受控推理 Controlled Generation | `services/legal_reasoning/` | Framework Registry + Router |

### 关键发现

`services/legal_reasoning/` 已经包含 Skill Architecture 的**雏形**：
- `registry.py`：从 classification 到 framework adapter 的映射
- `router.py`：`classify_case_type()` + `get_framework()` 分类选择
- `frameworks/contract_breach_v1.py`：带 `methodology_version`、`element_template_version` 的方法论

但该架构仅覆盖合同违约一个分类，且未提供通用技能层（对劳动争议、类案对比、请求权分析等能力不可达）。

### 开源项目 Legal-Skills-Chinese 参考

设计思想借鉴（非复制）：
- **方法论驱动**：每个技能封装「法律实务方法论 + Prompt + 检查规则」
- **分类组织**：按 litigation / contract / labor 等案件领域划分
- **输入输出标准化**：明确的 input/output 契约
- **版本化**：prompt 与方法论带版本号

## 2. Skill Architecture 设计

### 抽象层（新增 `backend/app/skills/`）

```
Workflow
   ↓
SkillRouter (skills/router.py)      ← 根据案件类型选择技能
   ↓
SkillRegistry (skills/registry.py)  ← 不可变技能注册表
   ↓
BaseSkill (skills/base.py)          ← 技能基类，封装元数据/输入输出/校验
   ↓
LLM Gateway / Validator
```

### 架构三原则

1. **Skill 不替代 Workflow**：Skill 是能力模块，不是新流程。Workflow 调用 SkillRouter，Router 选技能，技能调 LLM，结果过 Validator。
2. **可管理**：SkillRegistry 支持查询、列出、解析。
3. **可审计**：SkillInvocation 记录技能调用元数据（技能名/版本/分类/prompt版本/状态）。

## 3. 代码修改列表

### 新增（Skill 架构核心）

| 文件 | 作用 |
|------|------|
| `backend/app/skills/__init__.py` | 包入口，导出公共 API |
| `backend/app/skills/base.py` | `SkillMetadata`、`SkillInvocation`、`BaseSkill` 基类 |
| `backend/app/skills/registry.py` | `SkillRegistry`、`SkillRegistration`、`get_default_registry()` |
| `backend/app/skills/router.py` | `SkillRouter`、`CaseContext`、`case_type→skill` 映射 |
| `backend/app/skills/_build.py` | 默认技能注册表组装 |

### 三个核心 Skill

| Skill | 文件 | 说明 |
|-------|------|------|
| **请求权分析** | `skills/litigation/claim_analysis_v1.py` | 六类请求权逐项分析，不允许默认损害赔偿，fail-closed |
| **证据分析** | `skills/litigation/evidence_analysis_v1.py` | 生成证据矩阵：事实→证明目的→证据→强度→缺口 |
| **类案分析** | `skills/litigation/case_comparison_v1.py` | 类案因素对比：相似/差异/裁判关键/适用度/风险 |

### 复用受控生成

| Skill | 文件 | 说明 |
|-------|------|------|
| **合同违约分析** | `skills/contract/breach_analysis_v1.py` | 包装 `contract_breach_v1` 框架，演示 Skill 与 Controlled Generation 组合 |

### 前端（零新增页面）

| 文件 | 变更 |
|------|------|
| `frontend/.../ReasoningVisualization.tsx` | AI 审计层增加「本次 AI 使用技能」区块（Skill 名称 + 版本 + 说明） |

## 4. 新增能力

### Skill 1：请求权分析（最高优先级）

解决 Sprint 7.1 最大问题（GLM 默认选择 BREACH_DAMAGES）：

- **六类请求权逐项分析**：继续履行 / 解除终止 / 违约损害赔偿 / 返还 / 确认法律关系 / 费用报酬
- **不允许默认赔偿**：`breach_damages` 仅在请求目标明确包含 "赔偿/违约金/损失" 时才适用
- **Fail closed**：模型未返回的请求权自动标记为不适用，绝不再尝试推断
- 本地启发式 fallback 在 LLM 不可用时仍保持六类完整

验证结果（测试通过）：请求"解除合同、退还款项、支付违约金"→ 正确识别解除/返还/损害赔偿三类，性能不误判。

### Skill 2：证据矩阵

- 每个已确认事实 → 证明目的 → 支持证据 → 证明强度 → 缺口
- 语义关键词匹配（合同/付款/解除/交付/变更/劳动/违约/沟通八类）
- 中文匹配经过实测验证

### Skill 3：类案因素对比

- 相似因素 / 差异因素 / 裁判关键因素 / 适用程度（高/中/低）/ 风险提示
- 为未来真实案例 MCP 接入准备

## 5. 与 Controlled Generation 的结合

Skill Architecture **不替换** Controlled Generation，而是提供统一调用入口：

- `contract/breach_analysis@v1` Skill 直接包装 `contract_breach_v1` 框架，作为 CG 的对外能力门面
- Claim Analysis Skill 的 fail-closed 设计原则与 CG 的「结构可控」一致
- 未来可将 CG 的 ClaimFrameworkDefinition 映射为 Skill 的 claim_type 枚举

风险取舍说明：
- 为最小化破坏，Story 中的 `contract_breach_analysis_v1` 仅返回框架元数据，未在 Sprint 内接入完整 CG candidate 生成管线（以避免破坏 `service.py` 的既有事务边界）。这是刻意保守的选择。

## 6. 下一阶段建议

1. **真正接入 LLM**：将三个 Skill 的 `run()` 从 fallback 切换到 LLM Gateway 结构化输出（当前已具备 `generate_structured` 接口，可配置密钥后启用）
2. **Claim Skill 对接受控生成**：将六类请求权枚举映射到 CG 的 ClaimFrameworkDefinition
3. **Labor 领域**：实现 `employment_relationship`、`termination_analysis` 两个劳动技能
4. **Prompt 模板化**：将 `claim_analysis_v1.py` 等内嵌 Prompt 迁移到 `.md` 模板文件并版本化
5. **Skill 审计持久化**：将 SkillInvocation 写入 AIExecutionLog，供合规追踪
6. **Router 覆盖更多案件类型**：补充知识产权/公司纠纷等分类映射
7. **前端增强**：法律研究/类案页面集成 Skill 的推荐原因展示

## 7. 测试结果

```
后端: 326 passed, 6 skipped
  - 包含 313 项既有测试（未回归）
  - 新增 13 项 Skill Architecture 测试：
    · Registry：列出/解析/拒绝未知/拒绝 category 不匹配 (4)
    · Router：合同/劳动/分类过滤 (3)
    · Claim Skill：六类无默认赔偿/不默认 damages/fail-closed (3)
    · Evidence Skill：矩阵生成/缺口标记 (2)
    · Case Comparison：因素分析结构 (1)

前端: pnpm build 通过
```
