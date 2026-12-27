# LexFlow Legal Research Architecture Audit

审计日期：2026-08-05
审计范围：法规研究、类案检索、Skill Runtime、LLM Gateway、来源 Validator、发布校验、版本与审计链、现有案件工作区。

## 1. 当前架构

```text
正式 CaseIssue
  ↓（确定性 Query Builder）
LegalSearchQuery：一个争点一个查询
  ↓（律师逐个确认查询）
MCP Provider：Fake MCP / PKULAW MCP
  ↓
Normalize + Source Validator
  ↓
IssueLegalCitation：pending
  ↓（律师逐条 adopted / rejected）
LegalResearchRun.publish
  ↓
每个争点至少一个 adopted citation
  ↓
逐争点法律分析只读取已发布、未失效的 adopted citations
```

### 1.1 AI 目前在哪里参与

- 正式 `generate_queries` 没有调用 LLM。`llm_suggested_terms_json` 被写成空数组。
- `/legal-research/recommend-sources` 可以调用 LLM，但尚未进入正式法规研究工作台，也未形成版本化推荐记录。
- 该推荐接口读取案件级 `LegalSourceRecord`，没有严格限制为当前 query 的 citations，存在跨争点推荐风险。
- 推荐失败时会返回关键词启发式结果，虽标记 `HEURISTIC_FALLBACK`，但没有进入统一的正式研究契约。
- 来源效力校验是确定性 Validator，不依赖 LLM，这是正确边界。

### 1.2 人工目前在哪里介入

- 律师确认或修改每个争点的检索条件。
- 律师逐个执行 MCP 查询。
- 律师逐条采用或拒绝来源；WARNING / UNKNOWN 来源必须确认警告。
- 律师发布研究版本。
- 发布后修改 adopted citation 会使研究及下游结果失效。

### 1.3 技术流程与律师工作流的差异

| 当前步骤 | 技术意义 | 对律师是否直接有价值 |
| --- | --- | --- |
| 一个争点生成一个 query | 便于数据库关联 | 不足以表达一个争点内的多个法律问题 |
| 展示 query revision/hash | 版本和幂等审计 | 应放在审查/审计层 |
| 返回若干 citations | 保存 MCP 结果 | 数量不代表研究覆盖完成 |
| 每条 adopted/rejected | 形成可追溯选择 | 有价值，但应由 AI 先排序并解释 |
| 每争点至少一条法条 | 简化发布校验 | 法律上过度机械，可能诱导无意义挂接 |
| Validator 校验效力/版本 | 防止不可用来源进入分析 | 必须保留且继续 fail closed |

## 2. 核心问题

### 2.1 争点不等于可直接检索的法律问题

示例争点：公司是否违法解除劳动合同？

实际至少包含：

1. 双方是否存在劳动关系；
2. 用人单位主张的解除事由对应哪一规范；
3. 解除事由的构成要件是否满足；
4. 解除程序和通知义务是否履行；
5. 举证责任由谁承担；
6. 若构成违法解除，责任方式和赔偿计算规则是什么。

当前 Query Builder 会把争点标题、案件类型、请求权、要件、抗辩、举证提示和法律关系合并成最多十二个检索词，但不会先形成“该争点需要哪些规范支撑”的结构化计划。因此：

- 同一个宽查询可能混合召回实体规则、程序规则和赔偿规则；
- 某一具体构成要件是否已经覆盖不可判断；
- 未检出来源时无法区分“无需独立法规”和“查询设计失败”；
- 不同争点可能重复检索、重复采用同一规则。

### 2.2 法规数量是错误完成指标

“检索到 20 条、采用 3 条”只能证明数据库返回和人工选择发生过，不能证明：

- 请求权基础已覆盖；
- 全部必要构成要件已有规范；
- 存在的例外、但书或抗辩已检索；
- 程序、时效、举证责任和责任方式已覆盖；
- 来源对应案件发生时点的有效版本；
- 采用来源与当前争点而非其他争点相关。

律师真正需要的完成标准应是“必要法律问题的支撑槽位均已覆盖”，而不是 citation 数量。

### 2.3 并非每个争点都需要独立法规

建议区分：

- `required`：法律结论依赖独立规范，例如请求权基础、解除条件、赔偿标准；
- `contextual`：规范用于解释或提供证明框架，但主要结论依赖事实和证据；
- `not_required`：当前争点主要是事实真伪、证据可信性或已由另一争点共享规范覆盖。

`not_required` 不能由 AI 自动生效；必须保存 AI 建议、理由、律师确认、版本和时间。

### 2.4 当前推荐接口不能直接作为正式排序器

问题包括：

- 候选来源从案件全局来源表读取，而非当前 query 的 citations；
- 输入没有 support slot，无法说明一条法规具体支撑哪个法律问题；
- 输出使用 source index 而非强约束 citation id；
- 没有把推荐结果持久化到 citation，刷新后丢失；
- 没有推荐版本、输入 digest、输出 digest 和 stale 规则；
- 失败时返回启发式结果，不适合进入正式 AI 推荐层；
- 前端没有呈现结构化推荐结果。

### 2.5 当前类案能力不是正式真实类案检索

- `CaseRetrievalService` 默认 `FakeCaseRetrievalProvider`。
- 前端已明确标识虚构演示案例，这是正确边界。
- `/case-retrieval/recommend-cases` 的推荐结果没有持久化到 citation，也未成为正式排序版本。
- `CaseComparisonService` 默认 `_fake_ai_response`，会产生固定建设工程式比较文本，不应作为真实劳动案件分析。

在真实裁判文书 Provider 接入前，本轮只能把“因素匹配与排序契约”做成可审计框架，并继续明确 Demo/Fake 状态，不能宣称真实类案能力上线。

## 3. 目标架构

```text
正式争点 + 已确认事实 + 请求权/分析目标
  ↓
Legal Support Planning Skill（AI 建议，结构校验）
  ↓
Support Plan Version
  ↓（律师确认/修改）
Support Slots
  ├─ claim_basis
  ├─ element
  ├─ exception_defense
  ├─ procedure
  ├─ burden_of_proof
  ├─ remedy
  └─ calculation
  ↓
每个 required/contextual slot 生成独立 LegalSearchQuery
  ↓（律师确认）
MCP
  ↓
Normalize + 现有 Source Validator
  ↓
当前 query citations
  ↓
LLM Citation Ranking（只能引用当前 citation_id）
  ↓
结构化推荐：relevance / reason / limitations / related facts
  ↓（律师 adopted/rejected，AI 永不自动采用）
Support Slot Coverage Validator
  ↓
发布研究版本与 digest
```

## 4. 建议数据契约

### 4.1 LegalSupportPlan

```json
{
  "issue_id": 1,
  "version": 1,
  "support_requirement": "required",
  "reason": "该争点涉及请求权成立，需要独立规范依据",
  "review_status": "pending",
  "slots": []
}
```

### 4.2 LegalSupportSlot

```json
{
  "slot_key": "termination_procedure",
  "type": "procedure",
  "title": "解除程序规则",
  "required": true,
  "question": "解除通知和工会程序需要满足什么要求",
  "status": "uncovered"
}
```

### 4.3 Citation Recommendation

```json
{
  "citation_id": 123,
  "support_slot_id": 9,
  "rank": 1,
  "relevance": "direct",
  "reasoning": "该条直接规定当前解除事由的实体条件",
  "support_direction": "neutral",
  "related_fact_ids": [15, 18],
  "limitations": "需核对解除发生日的有效版本"
}
```

LLM 不得返回来源正文，不得生成新 citation id，不得跨 query 引用。

## 5. Validator 边界

保留：

- MCP 响应结构验证；
- 来源标准化；
- 来源身份和正文 hash；
- 生效、废止、修订和未知状态检查；
- WARNING / UNKNOWN 人工确认；
- 发布后的 stale 传播；
- adopted citation 才能进入法律分析。

新增：

- Support Plan 输出结构验证；
- slot key/type/required/question 验证；
- required slot 必须有已执行 query；
- required slot 必须至少有一个有效 adopted citation；
- contextual slot 可由律师确认“无独立来源”，但必须记录原因；
- not_required 计划必须经律师确认；
- 推荐结果中的 citation id 必须属于当前 query；
- 推荐只能排序，不能改变 selection_status。

## 6. AI 与人工边界

| 环节 | AI | 律师 |
| --- | --- | --- |
| 支撑计划 | 提议 requirement 和 slots | 确认、修改、删除、补充 |
| 查询生成 | 为每个 slot 提议词项和文种 | 修改并确认查询 |
| MCP | 不参与来源创造 | 决定是否执行 |
| 来源排序 | 只对 MCP citations 排序和解释 | adopted/rejected |
| Validator | 不参与确定性效力判断 | 确认 WARNING / UNKNOWN |
| 发布 | 不允许自动发布 | 由律师发布版本 |
| 类案因素 | 对真实 Provider 返回的案例做因素匹配 | 判断可借鉴性和风险 |

## 7. 实施顺序与风险控制

1. 新增 Skill、结构校验和单元测试；
2. 新增 support plan/slot/recommendation 持久化与 migration；
3. 保持旧数据兼容：旧 run 可读取，但不能伪装成 slot coverage 完成；
4. 生成新 run 时调用 Skill；生产禁 fallback 时 fail closed；
5. 查询唯一键从“issue + revision”扩展为“issue + slot + revision”；
6. 排序器严格使用当前 query citations 并写 AIExecutionLog；
7. 发布校验改为 coverage validator；
8. 前端沿用顶部争点条，显示 slot coverage；
9. 类案仅实现可审计因素排序框架，Fake Provider 始终明确标识；
10. 运行迁移、服务、API、前端构建与端到端测试。

## 8. 审计结论

当前模块具有可靠的来源效力校验、版本失效传播和人工采用边界，但研究组织方式仍以数据库查询和 citation 数量为中心。升级重点不应是“再加一个 AI 推荐按钮”，而应是先把争点拆成可验证的法律支撑槽位，再让 MCP、LLM 排序和律师采用围绕这些槽位工作。
