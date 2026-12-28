# LexFlow 真实北大法宝类案 MCP 接入报告

## 结论

已完成类案检索的真实 Provider 接入边界和运行代码，但当前不能宣布“真实类案已上线”：此前对现有北大法宝 endpoint 的 `tools/list` 检查只发现 `search_article` 与 `get_article` 法规工具，没有裁判文书/案例搜索工具。代码因此采用独立、配置化的类案 MCP Provider；在案例工具未开通前，类案运行会保持明确失败关闭，不会把法规结果或虚构案例冒充真实类案。

## 已实现

- `CASE_RETRIEVAL_PROVIDER` 工厂：显式支持 `fake` 与 `pkulaw`。
- `PKULAW_CASE_MCP_URL`、`PKULAW_CASE_MCP_TOKEN`、`PKULAW_CASE_MCP_SEARCH_TOOL` 等独立配置；也支持在明确配置下复用法规 MCP endpoint。
- 复用现有 HTTPS、Token、TLS、超时、重试、JSON-RPC/SSE 和响应大小限制的 `McpHttpTransport`。
- 独立类案响应解析器：仅接受结构化 JSON 案例列表，兼容常见的 `records/cases/items/results/data` 外层字段和常见中英文映射。
- 真实 Provider 名称固定为 `PKULAW_CASE_MCP`，进入现有 `JudicialCaseRecord`、来源 Validator、类案排序、律师确认和发布版本链。
- Provider 错误、工具不存在、响应非结构化、缺少 record id 等情况均失败关闭，不自动切换 fake。
- 真实案例进入后，候选排序和独立类案比较均通过统一 `LLMGateway`；比较阶段记录 `Case Comparison Skill`、`case-comparison.v1` 和真实模型审计。
- 前端按 Provider 显示“北大法宝类案 MCP”或“演示数据”，不再把所有类案固定显示为演示数据。

## 保留的边界

- MCP 返回候选之前，LLM 不搜索案例；LLM 只能在当前查询的候选 citation 集合内排序、比较和说明未知信息。
- LLM 不得创建案号、法院、裁判日期、裁判理由或事实；来源字段由服务端 Validator 重新核验。
- 律师仍需集中采用/拒绝并发布正式类案研究版本；排序不会自动成为正式引用。
- `FAKE_CASE_PROVIDER` 只保留给显式本地测试和演示，不能作为真实类案能力宣传。

## 测试

本轮针对性测试：`12 passed`，覆盖配置缺失、Token 格式、Provider 工厂、结构化响应解析、缺 record id、MCP 工具名和传输错误映射；既有类案服务、比较和 API 测试一并通过。完整后端回归为 `360 passed, 6 skipped`；前端 `pnpm build` 通过；`git diff --check` 通过。

## 目前必须由用户/服务方提供的信息

请向北大法宝确认当前账号是否已开通裁判文书/案例库 MCP，并取得：

1. 案例 MCP endpoint（官方说明为 `https://apim-gateway.pkulaw.com/mcp-case`）；
2. 案例搜索工具名（官方说明为 `get_case_list`）；
3. 账号已订阅该服务且 Token 有权限；
4. 返回字段契约（官方说明包括 `CaseFlag`、`Court`、`LastInstanceDate`、`Ascertain`、`ControversialFocus`、`Identified`、`RefereeBasis`、`RefereeResult` 和 `Url`）。

不需要把 Token 发到聊天中。拿到契约后，只需在 `backend/.env` 写入对应的私有变量、重启后端，并用虚构案件执行一次：生成查询 → MCP 查询 → LLM 因素排序 → 律师确认 → 发布。验收时应看到 provider=`PKULAW_CASE_MCP`，且 AI 审计中存在 `Case Comparison Skill`，全流程不存在 `FAKE_CASE_PROVIDER`。
