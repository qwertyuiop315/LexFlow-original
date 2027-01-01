# 云端部署

推荐生产拓扑采用同域多服务部署：

- Vercel Services：在一个项目内同时部署 `frontend/` 的 Next.js 前端与 `backend/` 的 FastAPI 后端，后端统一挂载在 `/api`。
- Neon Postgres：保存案件、审计记录和加密后的服务凭据；数据库必须先迁移到 `0030_case_ids`。
- Vercel Private Blob：持久保存上传的案件材料，生产环境使用 `STORAGE_PROVIDER=vercel_blob`。
- Vercel Deployment Protection：当前版本必须启用团队登录保护；在确认各入口的身份校验、租户隔离和对象级授权前，不得把生产域名无保护地公开。

根目录 `vercel.json` 使用当前公开版 `services + rewrites` 配置。生产前端通过同源 `/api` 调用后端，不依赖 `localhost`，也不需要跨域转发。

## 上线前安全边界（必读）

当前版本提供后端加密的 BYOK（Bring Your Own Key）能力。管理员可在前端“服务接入”页面填写 DeepSeek 等模型服务的 API Key；浏览器只在提交时发送一次，后端使用 `API_KEY_ENCRYPTION_SECRET` 加密后写入数据库，设置查询接口仅返回配置状态和末尾提示，不回传完整密钥。API Key 不得写入前端环境变量、源码、构建产物、日志或部署说明。

生产环境必须同时配置以下后端 Secret：

- `ADMIN_SETTINGS_TOKEN`：保护模型提供方切换、API Key 写入/删除和连接测试等管理接口。生产模式缺少该值时，管理接口会拒绝服务。令牌应为独立生成的高强度随机值，只提供给受信任管理员。
- `LEXFLOW_ACCESS_TOKEN`：保护案件、材料、研究、导出和管理 API 的部署级访问口令。浏览器只保存在当前会话；公开健康检查与口令校验接口不返回业务数据。LexFlow 手机端没有口令，所以 `/pocket/` 下只有建移交要查口令：取送材料靠会话号和令牌，法规库是公开内容，云端润色按来源地址限次数。手机也过不了 Vercel Deployment Protection 的登录，开着它时“接手一件事”连不上手机。
- `API_KEY_ENCRYPTION_SECRET`：加密数据库内 BYOK 凭据的主密钥。它必须是稳定、独立备份且仅后端可见的 Fernet 密钥；不得使用模型 API Key 代替，也不得暴露给 Vercel 前端。
- `LEXFLOW_ENV=production`：启用生产环境的安全失败策略，包括强制要求管理令牌。

`API_KEY_ENCRYPTION_SECRET` 在同一套生产数据库的整个生命周期内必须保持不变。直接替换主密钥会使已有加密 API Key 无法解密。确需轮换时，应先备份数据库，在受控维护窗口内清除或迁移旧凭据，替换主密钥后由管理员重新填写并逐项执行连接测试；完成验证前不要恢复业务访问。当前版本没有自动重加密工具，不应通过试错方式轮换。

本地保存的 DeepSeek Key 不会随代码或部署包上传。线上后端首次部署完成后，管理员必须打开线上“服务接入”页面，输入 `ADMIN_SETTINGS_TOKEN`，重新填写 DeepSeek Key，并点击“保存并检测”。不要把本地数据库、`.env` 文件或任何包含凭据的目录上传到代码仓库或部署包。

[律所模式](lawyer-guide.md)可管理工作空间成员权限。模型管理令牌控制整套部署共享的配置，不能用来隔离不同团队的密钥。因此本版本只适合受控演示或内部小范围验收，不适合直接作为公开多用户法律服务。正式部署必须启用 Deployment Protection。演示只使用虚构材料；即使后续绑定自定义域名，也必须先确认该域名同样受保护。

## 生成离线发布包

在项目根目录执行：

```bash
./scripts/package-release.sh <version>
```

脚本在 `dist/` 下生成 `lexflow-production-<version>.tar.gz` 和同名 `.sha256` 文件，只进行本地归档，不连接或上传到任何部署平台。解压后先核对 SHA-256，再按下文配置数据库、私有对象存储和生产 Secret。

```bash
cd dist
shasum -a 256 -c lexflow-production-<version>.tar.gz.sha256
```

## 部署到 Vercel Services

1. 在 Vercel 项目设置中将 Framework Preset 设为 `Services`，项目根目录保持仓库根目录。
2. 连接 Neon，确认生产环境存在 `DATABASE_URL`。生产或 Vercel 环境缺少该变量时，后端会拒绝以临时 SQLite 启动。
3. 在受控终端中使用生产 `DATABASE_URL` 执行 `alembic -c backend/alembic.ini upgrade 0030_case_ids`，并用 `current` 确认唯一 head。
4. 创建 Private Blob 并连接到项目，确认生产环境存在 `BLOB_READ_WRITE_TOKEN`，设置 `STORAGE_PROVIDER=vercel_blob`。
5. 配置后端 Secret：`LEXFLOW_ACCESS_TOKEN`、`ADMIN_SETTINGS_TOKEN`、`API_KEY_ENCRYPTION_SECRET`；两个访问口令均不得少于 24 个字符，加密主密钥必须是有效 Fernet Key。配置普通变量：`LEXFLOW_ENV=production`、`ALLOW_LOCAL_AI_FALLBACK=false`、`LLM_PROVIDER=deepseek`、`DEEPSEEK_MODEL=deepseek-chat`、`LEXFLOW_SEED_DEMO=false`、`NEXT_PUBLIC_API_BASE=/api`。
6. 启用 Vercel Authentication/Deployment Protection。未登录请求 `/api/cases` 不得返回业务数据。
7. 从项目根目录执行生产部署。部署完成后先验收 `/api/health`，再由管理员进入 `/settings/ai`，填写管理口令和 DeepSeek API Key，点击“保存并检测”。
8. 使用小于 4 MB 的单份虚构材料完成上传、脱敏、原件下载和单个分析工作单元验收。Vercel Functions 的服务器上传限制不适合大文件；大文件应在后续版本改为 Blob 客户端直传。

生产密钥只保存在 Vercel Secret、Neon 加密字段和管理员的安全备份中。不得把根目录 `.env.local`、`.vercel/`、本地数据库、浏览器记录或生产凭据放入发布包。

## Render 备用部署方案

1. 将项目推送到 GitHub、GitLab 或 Bitbucket。
2. 在 Render 中选择 New > Blueprint，并选择该仓库。
3. Render 会读取根目录的 `render.yaml`，创建 `lexflow-api` 服务和 `lexflow-db` PostgreSQL，并通过内部连接地址自动注入 `DATABASE_URL`。
4. Blueprint 默认使用 `STORAGE_PROVIDER=r2`。必须配置私有对象存储的 `S3_ENDPOINT_URL`、`S3_ACCESS_KEY_ID`、`S3_SECRET_ACCESS_KEY` 和 `S3_BUCKET_NAME`；配置缺失时应用拒绝以生产模式启动。
5. 将 `CORS_ORIGINS` 设置为 Vercel 的生产地址，例如 `https://your-project.vercel.app`。多个地址可使用逗号或空格分隔；如需允许 Vercel 预览地址，可另设 `CORS_ORIGIN_REGEX=https://.*\.vercel\.app`。
6. 在 Render 后端服务中选择模型提供方并填入对应密钥；密钥仅保存在服务端，用于新建 AI 案件的事实提取、争点识别和法律分析。
   - OpenAI：`LLM_PROVIDER=openai`、`OPENAI_API_KEY`，可选 `OPENAI_MODEL=gpt-4o-mini`。
   - 智谱 AI：`LLM_PROVIDER=glm`、`ZHIPU_API_KEY`，可选 `ZHIPU_MODEL=glm-4-flash-250414`。
   - Claude / DeepSeek / Kimi：分别配置 `ANTHROPIC_API_KEY`、`DEEPSEEK_API_KEY`、`MOONSHOT_API_KEY`；当前已验证的 DeepSeek 默认模型为 `deepseek-chat`；可在“服务接入”页面在线切换账户已开通的其他模型。
   - 智谱默认使用 `https://open.bigmodel.cn/api/paas/v4/`；只有在使用专属网关时才设置 `ZHIPU_BASE_URL`。
7. Blueprint 默认设置 `ALLOW_LOCAL_AI_FALLBACK=false`、`LLM_PROVIDER=deepseek` 和 `LEGAL_RESEARCH_PROVIDER=pkulaw`。法律推理与通用 AI 任务共享统一模型设置；调用失败会作为失败返回，不会伪装成真实模型结果。北大法宝法规和案例 MCP 地址已填入官方地址，Token 必须作为服务端 Secret 配置；缺失或调用失败时不会回退到 fake Provider。
8. Render 容器启动时先执行 `alembic upgrade head`，再启动 Uvicorn。全新 Blueprint 可直接初始化；已有生产数据库仍须先按下方数据库升级说明 备份、迁移并验证到 `0030_case_ids`，不要把首次自动升级当作备份替代品。
9. 部署完成后，确认 `https://<render-service>.onrender.com/health` 返回正常结果。

## 数据库升级和回滚

1. 停止应用并备份数据库、材料文件及原配置，先在备份副本试升级。此前已启用律所的 SQLite 部署如有管理员私人库，迁移进程须持有原 `LEXFLOW_FIRM_KEY`。请勿重新生成该值。个人模式无需设置。
2. 核对 `DATABASE_URL` 后，在 `backend` 的项目环境执行 `python -m alembic upgrade head` 和 `python -m alembic current`，确认 `0030_case_ids`。前端按原代理配置重新构建。升级涉及 SQLite 案件表重建，应预留空间。PostgreSQL 沿用原序列。若需回退，优先恢复配套的旧代码和备份。
3. 重新运行旧仓库索引以刷新头文件解析及相关证明，旧片段追踪结果可回看，重新复核前需重跑追踪。既有 Word 提取副本未被改写。涉及合并单元格或嵌套表格的旧材料建议与原件核对后重新提取，金额和事实结论需重新复核。
4. 新迁移保护后续 SQLite 自动分配的案件编号，并预留仍被工作空间引用的旧编号。若升级前已经发生同号复用，无法自动判断旧资料归属，请人工核对工作空间和关联案件。

PostgreSQL 请先对停写后的库执行 `pg_dump -Fc`，在独立库用 `pg_restore` 验证备份可恢复。核对迁移前后的案件数、材料关联、权限和抽样下载。旧库如无 Alembic 版本记录，先在副本核查实际表结构，禁止直接标记为最新版本。迁移失败时保持停写，保留故障副本并恢复匹配的应用、库、密钥和文件。不要以降级脚本代替数据恢复。

## 部署前端到 Vercel

1. 在 Vercel 中导入同一仓库。
2. 将 Root Directory 设置为 `frontend`。
3. 在 Vercel 项目环境变量中添加 `NEXT_PUBLIC_API_BASE`，值为 Render 后端地址，例如 `https://<render-service>.onrender.com`。
4. 部署后打开 Vercel 地址，确认首页能加载示例案件。

## 后续私有对象存储

生产环境的新上传材料必须写入私有的 S3 兼容对象存储；可使用 Cloudflare R2 或标准 S3 兼容服务，业务代码通过 `StorageService` 访问，不绑定供应商 SDK。生产环境默认拒绝 `local` 存储；仅受控演示可显式设置 `ALLOW_EPHEMERAL_STORAGE=true`，且不得上传真实案件材料。

### 3.1 创建存储桶和凭据

1. 创建一个专用于 LexFlow 的私有存储桶，不开启公开访问和静态网站托管。
2. 创建仅供后端使用的访问凭据，至少授予该桶的对象读取、写入、删除和列举/检查权限。
3. 不要把访问密钥写入仓库、Vercel 或浏览器端变量；只保存到 Render 后端服务的 Secret 环境变量。
4. Cloudflare R2 的 endpoint 通常形如 `https://<account-id>.r2.cloudflarestorage.com`，区域可填写 `auto`。其他 S3 服务按供应商给出的 endpoint 和 region 配置。

### 3.2 Render 环境变量

在 `lexflow-api` 的 Environment 页面配置：

```text
STORAGE_PROVIDER=r2
S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
S3_ACCESS_KEY_ID=<仅保存在 Render 的访问密钥 ID>
S3_SECRET_ACCESS_KEY=<仅保存在 Render 的访问密钥>
S3_BUCKET_NAME=<私有桶名称>
S3_REGION=auto
MAX_UPLOAD_SIZE_BYTES=20971520
```

标准 S3 兼容服务可将 `STORAGE_PROVIDER` 改为 `s3`。保存变量后手动部署当前版本。生产环境不要把 `STORAGE_PROVIDER` 留空或设置为 `local`；代码检测到 Render 环境但没有该变量时会拒绝文件存储请求，避免静默回退到实例文件系统。

### 3.3 云端验证

1. 新建测试案件并上传一个小型 TXT、PDF 或 DOCX。
2. 材料页应显示存储提供方、大小、类型、状态和上传时间，状态最终为“已就绪”。
3. 在对象存储控制台确认对象键符合 `cases/<case_id>/documents/<document_id>/<checksum>-<filename>`。
4. 点击下载，确认能够通过短期签名地址取得原文件；签名地址约 5 分钟后应失效。
5. 删除测试材料，确认数据库记录和桶内对象同时消失。
6. 检查 Render 日志，确认错误信息未输出访问密钥。不要把签名 URL 粘贴到公开日志，因为它在有效期内具有临时读取权限。

若上传失败，Document 会保留错误状态以便排查；若解析失败，原始对象仍会保留。旧 `legacy_local` 材料不会自动迁移，页面会说明原始文件可能不可用，但继续展示已解析文本。

## 本地环境变量

前端可复制 `frontend/.env.example` 为 `frontend/.env.local`，并设置实际后端地址。

后端可设置以下环境变量：

- `DATABASE_URL`：PostgreSQL 连接地址；不设置时继续使用本地 SQLite。
- `CORS_ORIGINS`：允许访问 API 的前端地址，多个地址可使用逗号或空格分隔。
- `CORS_ORIGIN_REGEX`：可选的前端地址正则；需要使用 Vercel 预览部署时可设为 `https://.*\.vercel\.app`。
- `STORAGE_PROVIDER`：本地和首个文本 Demo 为 `local`；需要持久上传材料时使用 `r2` 或 `s3`。
- `UPLOAD_DIR`：仅在 `STORAGE_PROVIDER=local` 时使用的本地目录。
- `S3_ENDPOINT_URL`、`S3_ACCESS_KEY_ID`、`S3_SECRET_ACCESS_KEY`、`S3_BUCKET_NAME`、`S3_REGION`：私有 S3 兼容对象存储配置。
- `MAX_UPLOAD_SIZE_BYTES`：单文件大小上限，默认 `20971520`（20 MiB）。
- `LLM_PROVIDER`：统一模型提供方，支持 `openai`、`claude`、`glm`、`deepseek`、`kimi`；数据库在线设置优先于该启动默认值。
- `LLM_MODEL`：可选的统一默认模型名称；网页切换时会把所选 Provider 的模型保存到数据库。
- `OPENAI_API_KEY`、`OPENAI_MODEL`：OpenAI 的服务端密钥和模型名称，默认模型为 `gpt-4o-mini`。
- `ZHIPU_API_KEY`、`ZHIPU_MODEL`：智谱 AI 的服务端密钥和模型名称，默认模型为 `glm-4-flash-250414`。
- `ZHIPU_BASE_URL`：可选的智谱网关地址，默认 `https://open.bigmodel.cn/api/paas/v4/`。
- `ANTHROPIC_API_KEY`、`CLAUDE_MODEL`：Claude 服务端配置。
- `DEEPSEEK_API_KEY`、`DEEPSEEK_MODEL`、`DEEPSEEK_BASE_URL`：DeepSeek 服务端配置。
- `MOONSHOT_API_KEY`、`KIMI_MODEL`、`MOONSHOT_BASE_URL`：Kimi/Moonshot 服务端配置。
- `ADMIN_SETTINGS_TOKEN`：模型设置与 BYOK 管理接口的管理员令牌；`LEXFLOW_ENV=production` 时必填，缺失时相关管理接口拒绝服务。该值只能保存在后端 Secret 中。
- `API_KEY_ENCRYPTION_SECRET`：加密数据库内 BYOK 凭据的稳定 Fernet 主密钥；生产环境必填并需独立安全备份。直接更换会使旧凭据不可读，轮换前必须安排迁移或重新填写全部服务 Key。
- `LEXFLOW_ENV`：运行环境标识；线上必须设为 `production`，以启用管理接口的安全失败策略。
- `ALLOW_LOCAL_AI_FALLBACK`：本地可设为 `true` 以启用明确标记的备用解析；生产环境必须设为 `false`，否则应用拒绝启动。
- `LEXFLOW_SEED_DEMO`：仅在显式设为 `true` 时于启动阶段写入 Demo fixture；生产环境必须保持未设置或设为 `false`。
- `LEGAL_RESEARCH_PROVIDER`：法律研究 Provider，支持 `fake`（默认、无真实网络请求）或 `pkulaw`。未知值会导致明确的配置错误；`pkulaw` 失败不会回退到 `fake`。
- `PKULAW_MCP_URL`：北大法宝法规 MCP HTTPS endpoint，当前已验证地址为 `https://apim-gateway.pkulaw.com/mcp-law-search-service/mcp`，仅在 `LEGAL_RESEARCH_PROVIDER=pkulaw` 时使用。
- `PKULAW_MCP_TOKEN`：北大法宝 Token，可填写原始值或带一个 `Bearer ` 前缀；后端只在内存中规范化。只保存在后端 Secret，不得提交、输出到日志或暴露给前端。
- `PKULAW_MCP_TIMEOUT_SECONDS`：北大法宝 MCP 请求超时秒数，示例值为 `10`。
- `PKULAW_MCP_MAX_RESULTS`：单次法规检索结果上限，示例值为 `20`。
- `PKULAW_MCP_VERIFY_TLS`：是否验证服务端 TLS 证书，默认 `true`；生产环境不得关闭。
- `CASE_RETRIEVAL_PROVIDER`：类案检索 Provider，支持 `fake`（明确标注的演示数据）或 `pkulaw`（需要裁判文书/案例 MCP 工具权限）。生产环境只能在案例工具已经开通并完成契约验证后设为 `pkulaw`。
- `PKULAW_CASE_MCP_URL` / `PKULAW_CASE_MCP_TOKEN`：北大法宝案例智能语义搜索 MCP 的 HTTPS endpoint 和 Token（当前 endpoint 为 `https://apim-gateway.pkulaw.com/mcp-case-search-service`，支持可选 `Bearer ` 前缀）；如果法规和类案工具共用 endpoint，可显式复用 `PKULAW_MCP_URL` / `PKULAW_MCP_TOKEN`，但不会自动把 `search_article` 当作案例工具。
- 当 `PKULAW_CASE_MCP_TOKEN` 已设置时，它会优先于共享的 `PKULAW_MCP_TOKEN`。若共享 Token 已开通 `search_case` 权限，建议将案例专用 Token 留空以直接复用共享凭据；保留失效的案例专用 Token 会先触发 401，再进入受控重试。
- 为避免密钥轮换造成业务中断，如果案例专用 Token 在实际 `search_case` 调用中返回 401/403，且同时配置了不同的 `PKULAW_MCP_TOKEN`，LexFlow 会以共享 Token 对**同一真实 MCP 请求**重试一次并记录安全日志；该重试不会切换到演示 Provider，也不会跳过来源、版本或律师确认校验。
- `PKULAW_CASE_MCP_SEARCH_TOOL`：案例搜索工具名，默认 `auto`。应用会通过 MCP `tools/list` 选择服务端实际公开的案例检索工具（当前语义案例服务为 `search_case`）；仅在供应商明确要求时配置固定工具名。
- `PKULAW_CASE_MCP_TIMEOUT_SECONDS` / `PKULAW_CASE_MCP_MAX_RESULTS` / `PKULAW_CASE_MCP_VERIFY_TLS`：类案 MCP 超时、结果上限和 TLS 校验配置。生产环境应保持 TLS 校验开启。
