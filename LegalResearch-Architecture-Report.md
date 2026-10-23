# LexFlow Legal Research Intelligence Architecture Report

报告日期：2026-08-05
实施范围：法律支撑规划、法规检索与排序、支撑覆盖校验、类案因素分析、律师工作台、版本与审计链。

## 1. 实施结论

法律研究不再以“每个争点找到至少一条法规”为完成标准，而是以“律师确认的必要法律问题是否均获得可核验来源支撑”为完成标准。

本轮保留了 MCP、来源标准化与 Validator、人工采用、发布版本、下游失效传播和 AI Execution Log。AI 不能创建法规或案例、不能跨查询引用来源、不能自动采用来源，也不能自动发布研究版本。

## 2. 新旧流程对比

### 旧流程

```text
争点
  → 单一宽查询
  → MCP 返回法规列表
  → 律师逐条筛选
  → 每个争点至少采用一条法规
  → 发布
```

该流程把数据库召回数量当作研究进度，无法说明请求权基础、构成要件、程序、例外、举证或计算规则是否完整覆盖。

### 新流程

```text
正式事实 + 正式争点 + 请求权/分析目标
  → Legal Support Planning Skill
  → 法律支撑计划（required / contextual / not_required）
  → 律师确认或修改计划
  → 多个 Support Slot
  → 每个 Slot 独立 Query
  → MCP
  → Normalize + Source Validator
  → LLM 仅排序当前 Query 的 Citation
  → 律师采用/拒绝
  → Support Slot Coverage Validator
  → 律师发布研究版本
  → 下游法律分析只读取已发布、已采用、未失效来源
```

## 3. Legal Support Planning Skill

新增 Skill：`legal_research/legal_support_planning@v1`。

输入包括：

- 案件类型；
- 已确认事实；
- 当前正式争点；
- 争点类型、构成要件与举证提示；
- 请求权类型与分析目标。

输出包括：

- `support_requirement`：`required`、`contextual` 或 `not_required`；
- 规划理由；
- 最多八个支撑槽位；
- 每个槽位的稳定键、类型、标题、法律问题、是否必须、建议检索词和规划理由。

支持的槽位类型：请求权基础、构成要件、例外与抗辩、程序、举证责任、责任方式、计算标准。

Skill 不执行检索、不返回法规、不作法律结论。生产真实 Provider 场景通过 LLM Gateway 调用并记录 `skill_name`、`prompt_version`、Provider、Model、延迟和结果；无真实 LLM 的测试/Fake 场景只生成明确标记为 `deterministic` 的保守计划。

## 4. 数据结构变化

新增 Alembic revision：`0015_legal_research_intelligence`。

新增表：

- `legal_support_plans`：保存争点支撑计划、版本、AI/规则生成方式、输入输出摘要和律师审查信息；
- `legal_support_slots`：保存每个法律问题、是否必须、建议词、豁免状态和排序。

扩展 `legal_search_queries`：

- 关联 `support_slot_id`；
- 保存槽位键和标题快照；
- 保存排序状态、Prompt 版本、输入与输出 digest。

扩展 `issue_legal_citations`：

- AI 排名、相关性、推荐理由、支持方向、使用限制、关联事实 ID；
- 推荐版本与 digest。

旧研究运行仍可读取；新运行使用槽位覆盖校验。数据库启动 guard 已更新为 `0015_legal_research_intelligence`。

## 5. 法规排序边界

排序输入严格限定为当前 `query_id` 已由 MCP 返回并落库的 citation：

- LLM 只能返回既有 `citation_id`；
- 必须逐一返回当前查询的全部候选；
- ID 缺失、重复、跨查询、排名不连续均 fail closed；
- 不允许返回或改写法规名称、条号和正文；
- INVALID 来源只能标记为不相关，且仍不能采用；
- 排序只写推荐字段，不改变 `selection_status`；
- 排序失败不会产生启发式法律推荐。

Fake MCP 场景只按效力状态确定性排列，并显示“未进行 AI 相关性判断、演示数据不得作为真实法规推荐”。

## 6. Coverage Validator

发布校验从“每个争点至少一条法规”改为“当前计划的每个 required slot 都已覆盖”。

覆盖的含义是：

1. 支撑计划已经由律师确认或修改；
2. 必需槽位存在当前查询；
3. 查询已人工确认并执行；
4. 槽位至少有一个通过既有来源 Validator 且由律师采用的 citation；
5. WARNING / UNKNOWN 来源已由律师明确确认；
6. INVALID 来源不能进入正式版本。

`not_required` 不会由 AI 自动生效，仍需律师确认并形成版本、时间和审计记录。

## 7. 前端工作台变化

没有新增独立页面。现有法律研究面板改为三级信息结构：

1. 顶部争点条：始终显示全部正式争点及 `已覆盖/待补充` 状态，避免上下滚动核对遗漏；
2. 当前争点：显示法律支撑计划及其 AI/规则生成边界，律师可一键确认，也可修改支撑类型、增删法律问题、调整类型和必需性；
3. 当前法律问题：横向切换请求权基础、构成要件、程序、举证、责任与计算等槽位，仅显示该槽位的查询和来源。

法规详情优先显示：当前支持问题、相关性、AI 推荐理由、使用限制；数据库正文、效力校验、来源追踪和人工决定仍保留。重复的页面级警告队列被移除，异常就地显示。

## 8. 类案因素分析

类案推荐接口已改为当前 query 范围内的因素分析：

- 相似事实；
- 关键差异；
- 裁判关键因素；
- 可借鉴点；
- 风险与支持价值。

真实候选来源接入后才调用 LLM Gateway。当前默认 Fake Case Provider 只产生明确标记的确定性演示排序，不生成虚构“AI 裁判理由”。所有结果持久化到 citation 的排名字段，不自动采用。

## 9. AI 与人工边界

| 环节 | 系统/AI | 律师 |
| --- | --- | --- |
| 法律支撑计划 | 建议法律问题和检索范围 | 确认、修改、增删、调整必需性 |
| 查询 | 依据槽位生成安全检索条件 | 修改并确认 |
| MCP | 返回数据库来源 | 决定是否执行查询 |
| 排序 | 只排序和解释当前候选 | 采用或拒绝 |
| 来源效力 | 确定性 Validator | 核验警告和案件时点 |
| 发布 | 计算覆盖和阻塞项 | 发布正式版本 |
| 类案 | 对真实候选做因素匹配 | 判断支持、不利或区别适用 |

## 10. 已知限制

- 默认类案 Provider 仍为 Fake，真实裁判文书类案检索尚未上线；UI 继续明确标识演示数据。
- 本地自动化测试使用 Fake MCP 和确定性规划，不等于真实北大法宝召回质量验收。
- 真实 LLM 与 PKULAW MCP 的相关性效果必须在具备外网和生产 Secret 的部署环境完成联网冒烟。
- `contextual` 槽位当前可作为可选查询存在；后续可增加“律师确认无需独立来源”的专门审计动作，但不能自动豁免 required 槽位。

## 11. 验证结果

- 后端完整测试：`351 passed, 6 skipped`；
- 前端生产构建：`pnpm build` 通过，案件工作区路由完成类型检查和静态构建；
- 数据库：本地 Alembic 从 `0014_skill_audit` 实际升级到 `0015_legal_research_intelligence (head)`；
- 代码差异检查：`git diff --check` 通过；
- 应用启动：Uvicorn 执行到 `Application startup complete`，说明 revision guard 与初始化通过；备用端口监听被当前执行沙箱阻止，因此未在该端口完成 HTTP `/health` 请求；
- 浏览器：已有本地案件页无 console error，但其运行中的旧 dev server 未在本轮构建后完成刷新，不能把该旧页面快照作为新法律研究 UI 的视觉验收结论。生产 build 是本轮前端验收的有效结果。
