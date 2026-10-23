# LexFlow Professionalization Report

日期：2026-08-05

## 1. 结论

本轮已将 LexFlow 的默认产品表达从“展示 AI 能力”调整为“支持律师完成案件工作”。首页、案件列表、案件工作区、材料处理、事实整理、争点梳理、法律依据、类案参考、分析意见和法律意见书均使用统一的法律实务语言。

模型、Prompt、Skill、执行方式和版本摘要没有删除，但已从默认工作层移入管理员页面、历史记录或技术审计展开层。模拟数据、备用模式和规则样例没有被包装成真实法律能力。

本轮未修改 Skill Runtime、LLM Gateway、Controlled Generation Validator、Benchmark scorer、数据库结构或版本追踪逻辑。

## 2. 文案修改统计

| 项目 | 审计前 | 本轮后 | 结果 |
| --- | ---: | ---: | --- |
| `frontend/**/*.{ts,tsx}` 中 `AI` 字面量 | 156 | 51 | 减少 105 处 |
| 用户可见高风险表达（AI 生成、AI 自动、AI 推荐、AI 推理等） | 36 | 0 | 默认层清零 |
| 裸 `Demo` 徽标 | 存在 | 0 | 统一为“演示数据” |
| 本轮涉及前端与文档文件 | — | 48 | 包含主路径、遗留文案和规范文档 |

剩余 `AI` 字面量主要来自稳定 TypeScript 类型和 API 字段（`AIOutput`、`AIExecutionLog`、`ai_relevance`）、管理员路由及代码注释。为避免破坏接口兼容，没有进行机械重命名。

## 3. 专业化改造前后对比

| 模块 | 之前 | 之后 |
| --- | --- | --- |
| 产品定位 | AI 法律推理工作台 | 案件分析工作台 |
| 案件入口 | 推理工作区 / 开始法律分析 | 案件工作区 / 新建案件 |
| 材料 | 材料与脱敏 | 材料处理 |
| 事实 | AI 自动提取事实 / 运行事实提取 | 事实草稿 / 开始事实整理 |
| 争点 | AI 识别争点 / 运行争点识别 | 争点草稿 / 开始争点梳理 |
| 法规 | AI 推荐法规 / AI 已排序 | 推荐法律依据 / 相关性排序 |
| 类案 | AI 因素匹配 | 类案参考建议 / 因素比较建议 |
| 分析 | AI 分析结论 / 运行分析 | 法律分析草稿 / 形成分析草稿 |
| 报告 | 生成法律分析报告 | 形成法律意见书 |
| 过程 | AI 推理进度 | 案件分析过程 |
| 上下文 | AI 上下文 / 推理上下文 | 分析记录 / 案件依据 |
| 管理设置 | AI 模型设置 | 模型与调用设置 |
| 状态 | AI 生成 / 需重新运行 | 系统草稿 / 需要更新 |
| 数据边界 | Demo / fallback / llm | 演示数据 / 备用模式 / 模型调用 |

## 4. 页面与交互修改

### 首页和案件列表

- 首页主语改为案件办理成果，说明系统协助与律师判断的边界。
- “最近 AI 动作”“最近推理”改为“最近处理记录”“最近办理”。
- 案件列表改为“案件管理 / 案件工作区”，新建按钮只描述用户行为。
- 首页能力名称统一为材料处理、事实整理、争点梳理、法律依据、类案参考和法律分析。

### 案件工作区

- 左侧流程改为“办理流程”，业务阶段改为案件准备、争点梳理、依据研究和意见形成。
- 右侧“推理上下文”改为“案件依据”；材料、事实、法律依据和类案参考作为当前引用展示。
- 工作台助手改为“案件辅助信息”，默认审查层展示证据、时间线、风险与清单；分析过程、修改记录和版本保留在审计层。
- “辅助分析案件”替代“AI 案件”，不再把实现模式当作案件的法律属性。

### 材料、事实与争点

- 材料页使用“敏感信息检测”“脱敏副本”，不再出现“AI 脱敏检测完成”等演示式表达。
- 事实页使用“开始事实整理 / 重新整理事实”，并明确输出是待审核事实草稿。
- 争点页使用“开始争点梳理 / 重新梳理争点”，并明确律师可确认、修改或删除。
- 事实、争点仍保留逐条审核、整体确认、版本历史和修改原因。

### 法律依据与类案参考

- 法规页面描述为：自动形成检索条件、查询数据库、整理推荐依据，律师集中审查并发布。
- “AI 推荐理由”改为“推荐依据”，“AI 置信度”改为业务相关性和适用提示。
- 类案页面使用相似事实、关键差异、裁判关键因素与风险限制，不使用相似度百分比或裁判预测语言。
- 独立研究入口不再错误声称“法规源尚未接入”，而是说明法律依据必须在具体案件内形成。
- 未接入真实裁判文书库时继续显示“演示数据，不得作为正式类案引用”。

### 分析意见与法律意见书

- 分析页将输出称为“法律分析草稿”，主操作改为“形成分析草稿”和“确认并发布分析意见”。
- 报告页主操作改为“形成法律意见书”，默认说明系统辅助整理与律师审核确认。
- 模型、数据模式和版本信息收进“技术审计信息”展开区。
- 对 `LOCAL_DETERMINISTIC` 报告明确显示“确定性模板组装”，不再因通用序列化默认值错误显示为“真实大模型”。

在本轮收尾阶段增加了一处状态诚实性修复（仅前端，不改变版本链）：

- 后端创建法律意见书草稿时仍写入 `review_status="已接受"`（为保持既有版本链与回归测试稳定，本轮未改动该后端契约）。
- 前端不再仅凭该字段把草稿显示为“已审核”。只有在报告已发布为正式版本、或存在对应的律师审理记录（report trace）后，才显示“已审核 / 已修改”；否则显示“待人工确认”，并在律师实际确认前不展示“正式发布”主按钮。
- 这避免了“草稿一生成就显示律师已审核、但没有任何审核决策记录”的误导。

事实与争点已正式发布后的重做路径：

- 事实与争点已经正式发布后，主按钮仍为“已确认事实/争点 Vx”并保持禁用，避免伪造重复确认。
- 同时在次级操作中提供“重新形成新草稿”，让律师在已确认状态下仍可基于最新输入重做，而不会误触发“确认并进入下一步”。

### 错误提示

- `apiErrorMessage` 增加 FastAPI/Pydantic 校验数组处理。
- 缺少必填字段时显示“提交内容不完整，请检查必填项后重试”，不再把 `detail/loc/type` JSON 直接暴露给律师。
- 未识别结构化错误时使用业务兜底文本，避免在默认界面展示原始 JSON。

## 5. API 链路审计

扫描到 64 个前端直接 API 调用点、114 个后端路由声明。当前在用的核心链路均存在对应后端入口：

| 用户工作 | 主要前端调用 | 后端路由 | 结论 |
| --- | --- | --- | --- |
| 新建案件 | `/cases`、`/ai-cases` | 存在 | 正常 |
| 案件工作区 | `/cases/{id}/workspace`、`/stage` | 存在 | 正常 |
| 材料 | `/documents/upload`、下载、删除 | 存在 | 正常 |
| 脱敏 | `/redactions/detect`、items、quick-apply、cancel、retry | 存在 | 正常 |
| 事实 | work-unit run、`/facts/{id}/review`、`/facts/adopt` | 存在 | 正常 |
| 争点 | work-unit run、issue POST/PATCH/DELETE/action、`/issues/adopt` | 存在 | 正常 |
| 证据 | `/workflow/run-evidence`、evidences、proof-chain、gaps | 存在 | 正常 |
| 法律依据 | `/legal-research/prepare-draft`、`confirm-draft` | 存在 | 正常 |
| 类案参考 | `/case-retrieval/prepare-draft`、`confirm-draft` | 存在 | 正常 |
| 类案比较 | `/case-comparison/generate`、GET | 存在 | 路由正常，能力限制见风险 |
| 分析意见 | work-unit run、`/ai-outputs/{id}/review`、`/analyses/publish` | 存在 | 正常 |
| 法律意见书 | `/legal-analysis-report`、review、publish | 存在 | 路由正常，审核体验见风险 |
| 请求权分析 | `/reasoning/generate`、snapshot | 存在 | 正常，使用专用 Provider 层 |
| 审计 | version-history、reasoning-trace、admin executions | 存在 | 正常 |

未发现当前引用组件调用不存在的 endpoint。旧版 `LegalResearchPanel`、`CaseRetrievalPanel`、`AnalysisPanel` 和 `AuditLayer` 当前无页面引用，未删除，以避免扩大本轮范围。

## 6. 模拟、备用与真实能力审计

### 已正确标识

- `FAKE_MCP`：前端显示“模拟法规源”。
- `FAKE_CASE_PROVIDER`：类案推荐页显示“演示数据，未接入真实裁判文书库，不得作为正式类案引用”。
- `fallback`：管理员调用记录和工作成果历史显示“备用模式”。
- `LOCAL_DETERMINISTIC` 报告：显示“确定性模板组装”。
- 数据库来源免责声明继续保留：检索出处不等于对本案当然适用。

### 发现但未修改核心逻辑的问题

1. `CaseRetrievalService` 默认使用 `FakeCaseRetrievalProvider`，真实裁判文书库尚未接入。
2. `CaseComparisonService` 默认使用 `_fake_ai_response`，并写入 `FAKE_CASE_AI`；本轮在页面增加规则样例生成器警告，但没有将其改造成真实模型能力。
3. 法律意见书由确定性模板汇总已批准分析，不是一次新的模型生成；本轮已修正前端形成方式标签。
4. 报告服务创建草稿时当前直接写入 `review_status="已接受"`。前端已据此不把草稿显示为“已审核”；但后端契约与回归测试保持稳定，本轮未改该字段。真正的“律师修改后保存人工版本、再正式发布”内联编辑界面仍未实现，报告页缺少完整的修改后再发布闭环。

## 7. LLM Gateway 审计

- 事实、争点和常规分析经 `agents.llm_provider` 进入统一 `LLMGateway`。
- 脱敏语义识别、证据分析、法律依据排序和类案排序均使用 `LLMGateway`。
- 业务服务未直接导入 OpenAI、Anthropic、GLM 或 DeepSeek SDK；直接 SDK/HTTP 调用集中在 `services/llm/gateway.py`。
- Controlled Legal Reasoning 是有意保留的架构例外：它通过 `services/legal_reasoning/providers` 的专用 Provider/transport 层执行，以维持 Controlled Generation 框架和 Validator 边界。本轮未改造该架构。

审计中发现一个后续需要单独修复的问题：`LegalReasoningService` 手工写入 Claim Decision 审计日志时，`provider` 固定为 `local-fallback`，但 `execution_mode` 可能被写为 `llm`；此外部分审计写入仍是 best-effort。该问题会影响审计语义准确性，本轮遵守“不修改 Skill Runtime、LLM Gateway 和 Controlled Generation”的限制，仅记录风险。

## 8. 测试结果

| 验证项 | 结果 |
| --- | --- |
| 后端完整测试 | `354 passed, 6 skipped, 13 warnings` |
| 前端生产构建 | PASS，13 个路由全部完成构建 |
| TypeScript | `pnpm exec tsc --noEmit` PASS |
| 差异检查 | `git diff --check` PASS |
| 高风险文案扫描 | 0 处 |

后端警告来自 Pydantic V2 旧式 `Config` 与 FastAPI `on_event` 弃用提示，不是本轮引入的失败。

## 9. 未解决风险与建议优先级

### P0：正式发布前必须明确

- 真实类案数据库仍未接入。不得对外宣称真实法院类案检索或类案裁判预测已上线。
- 生产环境必须设置 `ALLOW_LOCAL_AI_FALLBACK=false`，并配置真实法规数据源；本地 `.env.example` 仍以 fake 与允许备用模式为默认开发配置。

### P1：下一轮修复

- 将法律意见书草稿的后端初始状态由“已接受”改为“待复核”（同时更新受影响的回归测试），并补齐律师内联修改、保存人工版本、再正式发布的清晰闭环。本轮前端已先按“缺少审核记录即显示为待人工确认”处理。注意：本轮未改后端初始状态，是为了保持既有版本链回归测试稳定；这是下一轮被记录在案的修复项。
- 统一 Claim Decision 审计日志的 provider、model、execution_mode 与真实调用元数据，取消会吞掉审计错误的 best-effort 写入。
- 将类案比较服务正式接入 Skill Runtime/LLM Gateway；在此之前继续保持规则样例警告。

### P2：维护性整理

- 评估并删除或归档当前无引用的旧版法律研究、类案检索、分析和审计组件，避免后续维护两套文案与交互。
- 将后端部分历史错误消息中的“AI 输出”“新建 AI 案件”等内部术语逐步映射为产品语言，但不要破坏 API 字段与事件兼容。

## 10. 本地验收说明

生产构建和完整测试均已通过。构建后尝试重新绑定本地 `8000/3001` 端口时，当前 Codex 执行环境拒绝端口绑定权限，因此本轮最终没有保持本地开发服务运行；这是执行环境权限限制，不是应用构建失败。可在普通终端中分别运行：

```bash
cd /Users/lijiaxing/Documents/Codex/2026-07-10/lexflow-mvp-ai-fastapi-next-js/backend
source .venv/bin/activate
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```bash
cd /Users/lijiaxing/Documents/Codex/2026-07-10/lexflow-mvp-ai-fastapi-next-js/frontend
pnpm dev --port 3001
```

前端地址：`http://localhost:3001`；后端健康检查：`http://127.0.0.1:8000/health`。

## 11. 是否建议提交

专业化改造本身已通过测试、构建和差异检查，可以进入代码审查。但当前工作树包含多轮 Sprint 的大量既有未提交修改和未跟踪文件，不应使用 `git add -A`。提交前应按功能范围精确暂存，并将本报告中 P0/P1 风险保留在发布说明中。
