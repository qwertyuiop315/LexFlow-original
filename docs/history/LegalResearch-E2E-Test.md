# LexFlow Legal Research E2E Test

测试日期：2026-08-05
测试案例：完全虚构的劳动争议数据，不对应任何真实当事人、企业、案件、法规或裁判文书。

## 1. 场景

案件：`Demo 数据：违法解除劳动合同争议`
正式争点：`用人单位解除劳动合同是否合法并应否支付赔偿金`
抽象事实：劳动者入职、用人单位发出解除通知、劳动者主张违法解除赔偿金；当事人均使用脱敏占位符。

自动化用例：`backend/tests/test_legal_research_labor_e2e.py`

## 2. 实际执行链

| 步骤 | 验证内容 | 结果 |
| --- | --- | --- |
| 已确认事实 | 事实属于当前 material/fact version，且使用脱敏占位符 | 通过 |
| 正式争点 | 争点属于当前 issue version，包含解除实体、程序与赔偿目标 | 通过 |
| 支撑计划 | 生成 `required` 计划，拆分请求权基础、构成要件、程序、计算及举证问题 | 通过 |
| 律师确认 | 计划从 `pending` 变为 `confirmed`，保存 reviewer、reason、time | 通过 |
| 多查询 | 每个支撑槽位建立独立、可修订的 LegalSearchQuery | 通过 |
| MCP | Fake MCP 返回明确虚构的测试来源并落库 | 通过（仅测试传输与闭环） |
| 来源 Validator | VALID 可采用；INVALID 必须拒绝；警告来源需确认 | 通过 |
| 来源排序 | Fake 数据仅确定性排序并标记非 AI；不产生法律推荐 | 通过 |
| 律师采用 | 每个 required slot 由测试律师采用一个 VALID 虚构来源 | 通过 |
| Coverage Validator | 所有 required slot 为 covered 后才允许发布 | 通过 |
| 研究发布 | 形成 published version、query set digest 和版本链 | 通过 |
| 分析上下文 | 只输出已发布、已采用来源，并带 support_slot_id/title | 通过 |

## 3. 关键断言

- 支撑计划包含 `claim_basis`、`element`、`procedure`、`calculation`；
- 支撑计划经过人工确认；
- `coverage_complete == true`；
- 发布版本为 `V1`；
- 下游分析上下文中的每条 citation 均可追溯到具体支撑槽位；
- 所有测试来源标题均明确包含“虚构”；
- AI/规则排序不会改变律师采用状态。

## 4. 本测试未证明的事项

该本地测试没有宣称以下能力已经联网验证：

- 北大法宝 MCP 对劳动争议问题的真实召回率；
- 真实 DeepSeek/GLM 对支撑计划和法规排序的质量；
- 真实法规条文在案件发生时点的适用性；
- 真实裁判文书类案检索。

这些项目必须在部署环境中使用完全虚构案件、真实 Secret 和外网连接重新验收，并确认 AI Execution Log 的 `execution_mode=llm`。AI 推荐仍须由律师人工采用后才能进入正式研究版本。
