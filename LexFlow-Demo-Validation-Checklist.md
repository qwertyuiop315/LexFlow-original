# LexFlow Demo 验证清单（Demo Validation Checklist）

> 基于当前代码库对后端端点的实际注册情况、LLM 调用路由与审计接入，逐项核对用户全流程。标注尽量基于真实代码路径，不臆测。

## 用户流程总览

```
新建案件 → 脱敏 → 事实 → 证据 → 争点 → 法律研究 → 分析 → 报告
```

## 端点存在性与链路核对

| 步骤 | 后端端点（已确认注册） | 是否可运行 | 是否真实 AI | 是否 fallback | 是否审计 |
|------|------------------------|-----------|------------|--------------|----------|
| 1. 新建案件 | `POST /cases`, `POST /ai-cases` | ✅ | 判定（材料解析） | 否 | ✅ 与案例日志 |
| 2. 上传材料/脱敏 | `POST /cases/{id}/documents/upload`, `POST /cases/{id}/redactions/detect` | ✅ | ✅ LLM 检测(REGEX_AND_LLM) | ✅ 规则降级 | ✅ AIExecutionLog |
| 3. 脱敏确认 | `POST /redactions/{id}/confirm`, `quick-apply` | ✅ | 否（人工动作） | — | ✅ 决策轨迹 |
| 4. 事实提取 | `POST /cases/{id}/work-units/{uid}/run` | ✅ | ✅ LLM Gateway | ✅ 按 ALLOW_LOCAL_AI_FALLBACK | ✅ |
| 5. 证据 | `POST /cases/{id}/workflow/run-evidence` | ✅ | ✅ LLM(skill) | ✅ 关键字降级 | ✅ |
| 6. 争点识别 | `POST /cases/{id}/work-units/{uid}/run` | ✅ | ✅ LLM Gateway | ✅ 按策略 | ✅ |
| 7. 争点采用 | `POST /cases/{id}/issues/adopt` | ✅ | 否（人工） | — | ✅ 版本链 |
| 8. 法律研究 | `POST /cases/{id}/legal-research/generate-queries`, `recommend-sources` | ✅ | ✅ LLM 推荐 | ✅ 关键词兜底 | ✅ |
| 9. 法律研究发布 | `POST /cases/{id}/legal-research/publish` | ✅ | 否 | — | ✅ version chain |
| 10. 分析生成报告 | `POST /cases/{id}/legal-analysis-report` | ✅ | 确定性+分析汇编 | 否（确定性） | — |
| 11. 报告发布 | `POST /cases/{id}/reports/{pid}/publish` | ✅ | 否（人工） | — | ✅ 版本链 |
| 12. 受控推理 | `POST /cases/{id}/reasoning/generate` | ✅（端点存在） | ✅ 需真实数据 | 否（fail-closed） | ✅ |

## 真实 AI / Fallback 策略（按协议）

### 真实 LLM 验证（已完成）

- **Claim Decision Skill** 已用真实 GLM 在线验证，`AIExecutionLog` 记录 `execution_mode=llm`, `skill_name="Claim Decision Skill"`, `provider=glm`, `model=glm-4-flash-250414`。
- 缺 Key / fallback 均被显式写审计（`execution_mode=fallback`），**非静默**。

### Fallback 策略（统一 Gateway）

`generate_structured`（统一入口）依据 `ALLOW_LOCAL_AI_FALLBACK`：
- `true` → skill 内部 fallback，`execution_mode=fallback` 记录
- `false`（生产 render.yaml）→ 抛错，不静默 fallback

### 已知限制

- **Controlled Generation snapshot 全链路**：需已确认脱敏材料 + 带 `content_hash` 的确认事实。本地 demo 数据库事实缺 `content_hash`（seed 简化），因此 snapshot 需在完整生产数据管道下验证。
- **类案 MCP**：底层仍为 fake provider，类案对比为框架/因素分析，非真实裁判文书。

## 逐项核对结论

| 检查项 | 结论 |
|--------|------|
| 新建案件可运行 | ✅ |
| 脱敏可运行（真实检测） | ✅ |
| 事实提取可运行（真实/fallback 可切换）| ✅ |
| 证据可生成 | ✅ |
| 争点可识别/采用 | ✅ |
| 法律研究可生成/发布 | ✅ |
| 分析生成报告可运行 | ✅ |
| 受控推理端点存在 | ✅（需完整数据跑 snapshot） |
| 每个 AI 调用有审计 | ✅（LLM Gateway 统一审计，含 skill_name/execution_mode）|
| 禁止静默 fallback | ✅（fallback 显式落库）|

## 上线需补充验证（真实环境）

1. 完整生产数据下运行 Controlled Generation snapshot（含 content_hash 事实）
2. 真实北大法宝 MCP 在线
3. PostgreSQL 生产部署全链路（本机已验迁移）
4. 类案 MCP 接入真实裁判文书
