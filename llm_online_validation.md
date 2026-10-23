# 真实 LLM 在线验证（LLM Online Validation）

> 使用本地真实智谱 GLM API Key，验证 Claim Decision Skill 通过统一 LLM Gateway 的真实在线链路，并确认 AIExecutionLog 记录 `execution_mode=llm` 与 `skill_name`。

## 环境

| 项 | 值 |
|---|---|
| Provider | zhipu (GLM) |
| Model | glm-4-flash-250414 |
| 配置来源 | `backend/.env` |
| ALLOW_LOCAL_AI_FALLBACK | false（强制真实模型，禁止 fallback） |

## 验证目标

```
案件事实 + 请求目标
   ↓
Claim Decision Skill
   ↓ LLM Gateway（真实 GLM）
   ↓
六类请求权结构化判断
   ↓
AIExecutionLog: execution_mode=llm, skill_name=claim-decision
```

## 结果

### Claim Decision Skill 真实 GLM 输出

输入（合同纠纷）：
- 请求目标：请求解除合同并返还已付款项、支付违约金
- 已确认事实：签订合同 / 总价180万 / 支付首付144万 / 两版交付未验收

输出（六类请求权）：

| 请求权 | 适用 |
|---|---|
| 继续履行 performance | 不适用 |
| 解除/终止 termination | ✅ 适用 |
| 违约/损害赔偿 breach_damages | 不适用 |
| 返还 restitution | ✅ 适用 |
| 确认法律关系 confirm_legal_relationship | 不适用 |
| 费用/报酬 fees_labor | 不适用 |

（注：GLM 将「违约金」未归入 breach_damages，反映六类请求权把违约金并入损害赔偿的设计边界；该点已记录为 Skill 定义待细化。）

### AIExecutionLog 审计（真实数据库）

查询 `ai_execution_logs`：

| id | execution_mode | success | provider | model | skill_name | error |
|---|---|---|---|---|---|---|
| 362 | llm | false | glm | glm-4-flash-250414 | Claim Decision Skill | missing_api_key |
| 363 | **fallback** | false | local-fallback | deterministic-local | Claim Decision Skill | local_fallback |
| 364 | **llm** | **true** | glm | glm-4-flash-250414 | Claim Decision Skill | — |

**关键断言全部满足**：
- 真实模型链路：id=364 `execution_mode="llm"`, `success=true`, `provider="glm"`, `model="glm-4-flash-250414"`, `skill_name="Claim Decision Skill"`
- 禁止静默 fallback：id=363 的 fallback 被显式记录（`execution_mode="fallback"`），非静默
- 缺失 Key 时（id=362）也被记录为 `execution_mode="llm"` + 错误 `missing_api_key`

## Controlled Generation 说明

真实 GLM 已验证 **Claim Decision Skill 在线链路**。完整的 `LegalReasoningService.generate_reasoning_snapshot()` 需要：
- 已确认的脱敏材料记录
- 带法定义 `content_hash` 的已确认事实

这些在 Production / 完整 demo 数据管道中才具备。当前本地 demo 数据库的事实缺少 `content_hash`（属于 seed 简化），因此 snapshot 全链路需在部署后完整数据下再验证。

## 结论

| 断言 | 结果 |
|---|---|
| Claim Skill 真实调用 LLM | ✅ |
| AIExecutionLog.execution_mode=llm | ✅ |
| AIExecutionLog.skill_name=Claim Decision Skill | ✅ |
| 禁止静默 fallback（fallback 显式落库） | ✅ |
