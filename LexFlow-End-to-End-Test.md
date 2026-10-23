# LexFlow 端到端测试（End-to-End Test）

> 用全新临时 SQLite 数据库（alembic 0001→0014）模拟"合同纠纷"案件完整流程，通过 FastAPI TestClient 逐步调用 API，验证每步状态、数据落库与阶段推进。LLM 步骤以 `ALLOW_LOCAL_AI_FALLBACK=true` 走带审计的 fallback，验证"fallback 不静默"。

## 验证通过的完整主链（6 步全 200 + 数据落库）

| 步骤 | API | 状态 | 数据落库 |
|------|-----|:---:|---------|
| 1. 创建合同纠纷案件 | `POST /ai-cases` | ✅ 200 | case_id=1，inline 材料 1 份 |
| 2. 查看工作区 | `GET /cases/1/workspace` | ✅ 200 | documents=1 |
| 3. 脱敏检测 | `POST /cases/1/redactions/detect` | ✅ 200 | redaction record 生成 |
| 4. 一键采用脱敏 | `POST /redactions/{id}/quick-apply` | ✅ 200 | redaction confirmed |
| 5. 事实提取 | `POST /cases/1/work-units/{fact}/run` | ✅ 200 | facts=3 |
| 6. 确认+采用事实 | `POST /facts/confirm-all` + `/facts/adopt` | ✅ 200 | fact_version=1 |
| 7. 证据生成 | `POST /cases/1/workflow/run-evidence` | ✅ 200 | evidences=2 |
| 8. 争点识别 | `POST /cases/1/work-units/{issue}/run` | ✅ 200 | issues=3 |
| 9. 确认+采用争点 | `/issues/confirm-all` + `/issues/adopt` | ✅ 200 | issue_version=1 |

**版本链推进**：`fact_version=1, issue_version=1`（后续分析/报告版本依赖研究发布见下）。

## 依赖真实法规的研究→分析→报告

合同纠纷 `ai_case` 的**逐项法律分析**（IssueWorkbench 依赖 `legal_analysis` 输出 + 版本一致性）在设计上要求先**发布法律研究版本**（含 adopted citations）。

- `POST /cases/1/legal-research/generate-queries` → 200，active_run=awaiting_review
- 但 **confirm queries → run queries（需真实 PKULAW MCP）→ publish research** 在无外部 MCP 的沙箱中无法完成
- 因此逐项 `legal_analysis` 与 `legal-analysis-report` 无法在沙箱中完整推进

**结论**：这不是代码缺陷，而是产品设计——"分析必须基于已采用的法律依据"，且已有清晰错误响应（`409 请先正式发布当前法律分析集`），不是空白页。

## 异常/边界验证

- 未发布研究时 `run-analysis`：返回明确的 AI 法律分析（fallback），非空白
- 报告在分析未发布时：`409 {"detail":"请先正式发布当前法律分析集"}`（明确错误，非 500）
- fallback：evidence 生成 LLM 失败时走 fallback 并有日志（`Evidence LLM generation failed, using fallback`），非静默

## 结论

- 核心主链（创建→材料→脱敏→事实→证据→争点）**全链路 200 + 数据落库 + 版本推进**，无需外部依赖。
- 研究→分析→报告依赖真实法规检索（北大法宝 PKULAW），需在具备 MCP 凭据的部署环境完成端到端。
- 已发现"报告需先发布分析集"的正确错误路径，异常体验达标。
