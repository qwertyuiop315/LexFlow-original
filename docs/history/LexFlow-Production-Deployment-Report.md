# LexFlow Production Deployment Report

日期：2026-08-06
分支：`codex/skill-platform-integration`
发布提交：`330f81e release: deploy DeepSeek and PKULaw legal workflow`

## 1. 发布结论

前端已通过 Vercel 生产构建并发布到：

- 生产域名：[https://lexflow-mvp.vercel.app](https://lexflow-mvp.vercel.app)
- 本次部署产物：[https://lexflow-cw17xhf5g-jax9.vercel.app](https://lexflow-cw17xhf5g-jax9.vercel.app)
- Vercel 状态：`Ready`

后端尚未完成可验证的 Render 上线。Render 控制台在本次执行中连续在页面加载阶段超时，因此没有可核验的 Render 服务 URL、健康检查结果、迁移结果或运行日志。前端已发布不代表当前公网业务闭环已经完成。

## 2. 本次已完成

- 推送 `codex/skill-platform-integration` 到 GitHub。
- 发布提交 `330f81e`，包含 DeepSeek 默认配置、北大法宝法规与类案 Provider、法律支撑规划、候选排序、版本与审计链、前端审核工作台及测试。
- Vercel 项目 `lexflow-mvp` 使用 `frontend/` 完成生产部署。
- Vercel 构建日志确认：Next.js 编译、类型检查、静态页面生成和产物部署全部通过。
- Vercel 生产环境已有 `NEXT_PUBLIC_API_BASE` 配置项；本地读取值被平台保护，未在报告或日志中暴露。

## 3. AI 与检索能力边界

本地隔离数据库中的真实联网验收已确认：

- DeepSeek：真实调用，`provider=deepseek`、`model=deepseek-chat`、`execution_mode=llm`。
- 法规检索：真实北大法宝 `search_article` 返回候选；DeepSeek 只在 MCP 返回集合内进行排序和推荐，来源仍为 `pending`，不能自动采用或发布。
- 类案检索：真实北大法宝 `get_case_list` 工具已发现，但实际调用返回 `401 / 90001 Unclassified Authentication Failure`。当前不能宣称真实类案候选已经可用，也没有使用 fake 数据替代。
- 法律支撑规划、法规推荐和类案推荐调用均写入 `AIExecutionLog`；排序失败时不会静默生成确定性替代结果。

## 4. Render 上线前必须完成的步骤

在 Render 控制台中使用 GitHub 仓库 `507291249-creator/lexflow1000` 的 `codex/skill-platform-integration` 分支创建或更新 Blueprint。根目录必须使用 `render.yaml`，预期服务为：

- `lexflow-api`
- `lexflow-db`

仅在 Render Secret 中注入轮换后的新值，不要把密钥发到聊天或提交到 Git：

```text
DEEPSEEK_API_KEY
PKULAW_MCP_URL
PKULAW_MCP_TOKEN
PKULAW_CASE_MCP_URL
PKULAW_CASE_MCP_TOKEN
ADMIN_SETTINGS_TOKEN
CORS_ORIGINS=https://lexflow-mvp.vercel.app
```

同时确认：

- `LLM_PROVIDER=deepseek`
- `LLM_MODEL=deepseek-chat`
- `ALLOW_LOCAL_AI_FALLBACK=false`
- `LEGAL_RESEARCH_PROVIDER=pkulaw`
- `CASE_RETRIEVAL_PROVIDER=pkulaw`
- `PKULAW_CASE_MCP_SEARCH_TOOL=get_case_list`

部署完成后先检查：

```text
https://<实际-render-service>.onrender.com/health
```

再确认数据库迁移为 `0015_legal_research_intelligence`。Render 的 Docker 启动命令会执行 `alembic upgrade head`。

## 5. CORS 与 Vercel 回填

Render 服务 URL 确定后，确认 Vercel 生产变量 `NEXT_PUBLIC_API_BASE` 精确指向该 URL，并在 Render 中将 `CORS_ORIGINS` 设置为：

```text
https://lexflow-mvp.vercel.app
```

如果修改了 Vercel 变量，需要重新执行一次 Vercel Production Deployment；如果修改了 Render 环境变量，需要重新部署或重启 `lexflow-api`。

## 6. 线上验收顺序

使用完全虚构的案件，在 Render 可联网环境中按以下顺序验收：

```text
创建案件
→ 材料处理
→ 事实整理
→ 争点梳理
→ 法律支撑计划
→ 北大法宝法规检索
→ DeepSeek 法规候选排序
→ 北大法宝类案检索
→ DeepSeek 类案因素排序
→ 法律分析
→ 法律意见书
```

每个真实模型调用必须看到 `AIExecutionLog.execution_mode=llm`；法规和类案的每一个正式采用动作必须由律师完成，并形成版本记录。类案 MCP 若仍返回 `401 / 90001`，应停止该项验收并向北大法宝确认案例检索权限、剩余点数和 Token 绑定范围。

## 7. 已知风险

- Render 尚未完成可验证部署，因此公网前端当前可能无法创建案件或读取案件列表。
- 类案 MCP Token 当前已被实际调用验证阻断；代码保持 fail-closed。
- Render `/tmp` 上传文件不持久化；公网 Demo 应优先使用粘贴文本案件。
- 此前本地诊断可能暴露过旧密钥，部署前必须轮换 DeepSeek、法规、类案和智谱密钥；本报告不包含任何密钥。

## 8. 本地验证记录

- 后端：`364 passed, 6 skipped`
- 前端生产构建：通过
- 前端 TypeScript：`pnpm exec tsc --noEmit` 通过
- `git diff --check`：通过
- GitHub：分支已推送并设置 upstream
- Vercel：生产部署 `Ready`
- Render：未能在本次执行中完成控制台验证，不能宣称已上线
