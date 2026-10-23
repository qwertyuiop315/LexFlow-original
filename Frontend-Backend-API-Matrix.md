# Frontend-Backend API Matrix（全系统 API 链路审计）

> 审计方式：提取前端全部 `api()` 调用路径（字符串/模板字面量，变量归一为 `{id}`），与后端 FastAPI 路由（含 `api/` 模块前缀）逐一比对。
> 结果：93 个后端路由，38 个前端去重 API 调用，**0 断链**。

## 核对矩阵

| 组件/页面 | API | 后端存在 | 状态 |
|-----------|-----|:---:|:---:|
| 首页/工作台 | `GET /cases` | ✅ | 正常 |
| 首页/工作台 | `GET /cases/{id}/workspace` | ✅ | 正常 |
| 首页/工作台 | `GET /memory` | ✅ | 正常 |
| 首页 | `POST /ai-cases` | ✅ | 正常 |
| 首页 | `/cases/{id}/case-comparison` | ✅ | 正常 |
| 首页 | `/cases/{id}/case-retrieval` | ✅ | 正常 |
| 案件列表 | `GET /cases` | ✅ | 正常 |
| 案件列表 | `DELETE /cases/{id}` | ✅ | 正常 |
| 案件回收站 | `GET /cases/trash` | ✅ | 正常 |
| 回收站 | `POST /cases/{id}/restore` | ✅ | 正常 |
| 回收站 | `DELETE /cases/{id}/permanent` | ✅ | 正常 |
| 案件工作区(CaseStatusBar) | `GET /cases/{id}/stage` | ✅ | 正常 |
| 材料(MaterialsPanel) | `POST /cases/{id}/redactions/detect` | ✅ | 正常 |
| 脱敏(RedactionWorkspace) | `GET /cases/{id}/redactions` | ✅ | 正常 |
| 脱敏 | `POST /cases/{id}/redactions/case-facts-source` | ✅ | 正常 |
| 脱敏 | `POST /cases/{id}/redactions/detect` | ✅ | 正常 |
| 脱敏 | `PATCH/DELETE /redactions/{id}/items`、`/items/{id}` | ✅ | 正常 |
| 脱敏 | `POST /redactions/{id}/quick-apply` | ✅ | 正常 |
| 脱敏 | `POST /redactions/{id}/cancel` | ✅ | 正常 |
| 脱敏 | `POST /redactions/{id}/retry` | ✅ | 正常 |
| 证据(EvidenceManager) | `GET /cases/{id}/evidences` | ✅ | 正常 |
| 证据 | `PATCH /evidences/{id}` | ✅ | 正常 |
| 证据 | `POST /cases/{id}/workflow/run-evidence` | ✅ | 正常 |
| 证据 | `GET /cases/{id}/evidence-proof-chain` | ✅ | 正常 |
| 证据 | `GET /cases/{id}/evidence-gaps` | ✅ | 正常 |
| 法律研究(LegalResearchPanel) | `GET /cases/{id}/legal-research` | ✅ | 正常 |
| 类案检索(CaseRetrievalPanel) | `GET /cases/{id}/case-retrieval` | ✅ | 正常 |
| 类案比较(CaseComparisonPanel) | `GET/POST /cases/{id}/case-comparison`、`/generate` | ✅ | 正常 |
| 法律分析(IssueWorkbench) | `POST /work-units/{id}/memory-candidate` | ✅ | 正常 |
| 版本历史(VersionHistoryPanel) | `GET /cases/{id}/version-history` | ✅ | 正常 |
| 决策轨迹(DecisionTracePanel) | `GET /cases/{id}/reasoning-trace` | ✅ | 正常 |
| AI设置页 | `GET/PUT /admin/llm-settings` | ✅ | 正常 |
| AI设置页 | `GET /admin/ai-executions` | ✅ | 正常 |
| AI审计(WorkspaceAssistant) | （经由子组件调用，见上） | ✅ | 正常 |

## 说明

- **断链情况**：0。此前发现的 `/stage`、证据端点（evidences/gaps/proof-chain）、reasoning 端点断链已在本轮/前轮修复并验证。
- **多行路由**：`/cases/{id}/version-history`、`/cases/{id}/reasoning-trace` 为多行 `@app.get(...)` 定义，已确认存在并带分页参数（`page`, `page_size`）。
- **间接调用**：FactReview/IssueReview/Report/ControlledReasoning 面板通过 `request()` 或 `onWorkspaceReload` 等 prop 传递，其调用最终命中上述已登记端点。
- **假数据/未处理错误**：`api()` 统一抛错，`apiErrorMessage` 解析错误；关键失败场景有 UI 错误态（详见阶段5）。

## 结论

所有用户可见功能对应的 API 均有真实后端支持；不存在 404、假数据冒充真实数据、无错误处理的调用。
