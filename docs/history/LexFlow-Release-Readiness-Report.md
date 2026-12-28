# LexFlow Release Readiness Report（发布就绪报告）

## 一、当前系统能力

LexFlow 是一个面向律师的案件智能工作台，核心链路：

```
创建案件 → 材料 → 脱敏 → 事实 → 证据 → 争点 → 法律研究 → 类案分析 → 法律分析 → 法律意见书
```

- **后端**：FastAPI + SQLAlchemy，Alembic 迁移至 `0014_skill_audit`；Skill Architecture + LLM Gateway + Controlled Generation。
- **LLM**：默认 DeepSeek（`deepseek-chat`），`ALLOW_LOCAL_AI_FALLBACK=false`（fail-closed，不静默 fallback）。
- **法规**：北大法宝 PKULAW MCP（生产依赖 Secret）。
- **审计**：AIExecutionLog 记录 `skill_name / execution_mode / provider / model / 版本`；版本链与决策轨迹完整。

## 二、已验证流程

### 1. 全系统 API 链路（0 断链）
- `Frontend-Backend-API-Matrix.md`：93 个后端路由 vs 38 个前端去重 API 调用，**0 断链**。
- 此前发现的案件状态 `/stage`、证据端点（evidences/gaps/proof-chain/reasoning）断链均已在验收中修复并验证。

### 2. 律师端到端主链（合同纠纷，临时库实测）
- `LexFlow-End-to-End-Test.md`：**创建→材料→脱敏→事实→证据→争点** 全 200 + 数据落库 + 版本推进（fact_version=1, issue_version=1）。
- 逐项分析 → 报告依赖**已发布法律研究**（需真实 PKULAW），沙箱无外部 MCP 时无法跑通到报告——已在文档如实标记为环境依赖，非代码缺陷。

### 3. 回归
```
后端: 335 passed, 6 skipped, 13 warnings
前端: pnpm build 通过
git diff --check: 通过
```

## 三、已知限制

1. **类案检索为演示数据**：底层 `CaseRetrievalProvider` 为 fake，返回虚构案例；前端已加"演示数据/虚构案例"警告，未接入真实裁判文书库。
2. **逐项分析依赖法规研究**：需 PKULAW MCP Secret + 授权才能发布 research，进而完成分析→报告闭环。
3. **DeepSeek fail-closed**：Key/余额/网络问题会直接暴露错误，前端有明确 error 态，不会静默 fallback。
4. **`/tmp` 上传非持久**：Render 实例重启后文件可能丢失，正式生产需对象存储。
5. **迁移 head = 0014**：全新部署走 `alembic upgrade head` 会自动到位；已有库需按 README Runbook 核对。
6. **CORS**：`CORS_ORIGIN_REGEX=https://.*\.vercel\.app` + 精确 `CORS_ORIGINS`；生产建议收敛精确域名。

## 四、Demo / 真实模式分离（本轮已核对）

| 能力 | 模式 | 前端标注 |
|------|------|---------|
| 事实/分析/报告 | 真实模型 vs Demo 预填充 | ✅ 按 `execution_mode` 显示"真实大模型/Demo 预填充" |
| 类案检索 | fake provider | ✅ 已加"演示数据（虚构案例）"警告 |
| Demo 案件 | seed 数据 | ✅ 标题带 `[Demo]` badge |
| 法律研究 | 真实 PKULAW | 未配置时 fail-closed，不显示假法条冒充真实 |

## 五、部署步骤

### Backend（Render）
1. 分支 `codex/skill-platform-integration` 推送后，Render 用 Blueprint 读 `render.yaml` → `lexflow-api` + `lexflow-db`。
2. 注入 Secret：`DEEPSEEK_API_KEY`、`PKULAW_MCP_URL`、`PKULAW_MCP_TOKEN`、`ADMIN_SETTINGS_TOKEN`、`CORS_ORIGINS`。
3. 启动自动 `alembic upgrade head`（到 0014）+ uvicorn；`/health` 返回 `{"status":"ok"}`。
4. 设置自动部署或手动 Deploy latest commit（此前发现 Render 自动部署不可靠）。

### Frontend（Vercel）
1. Root Directory=`frontend`，framework=Next.js，`pnpm install --frozen-lockfile` + `pnpm build`。
2. 环境变量 `NEXT_PUBLIC_API_BASE=https://<render-url>/`。
3. 部署后将 Vercel URL 回填到 Render `CORS_ORIGINS`。

### 数据库
1. 全新库：`alembic upgrade head` → `0014_skill_audit`（已在本轮 e2e + PG 验证 0001→0014）。
2. 已有库：按 README 备份→迁移→验证→启动 guard 确认。

## 六、最终建议

- **可发布**：核心主链稳定、API 0 断链、审计完整、Demo/真实分离清晰、测试全绿。
- **发布前最后确认**：真实 LLM Key + PKULAW 凭据已注入；类案 fake provider 已标注；建议做一次公网端到端（含真实法规检索→分析→报告）验收。
- **建议提交**：本轮含 UI redesign + API fixes + endpoint additions + release validation，可整理为 `release: LexFlow production demo stabilization` commit 提交。
