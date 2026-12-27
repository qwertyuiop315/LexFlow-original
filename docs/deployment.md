# 云端部署

推荐生产拓扑采用同域多服务部署：

- Vercel Services：在一个项目内同时部署 `frontend/` 的 Next.js 前端与 `backend/` 的 FastAPI 后端，后端统一挂载在 `/api`。
- Neon Postgres：保存案件、审计记录和加密后的服务凭据；数据库必须先迁移到 `0018_pocket_handoffs`。
- Vercel Private Blob：持久保存上传的案件材料，生产环境使用 `STORAGE_PROVIDER=vercel_blob`。
- Vercel Deployment Protection：当前版本必须启用团队登录保护；在应用完成用户登录、租户隔离和对象级授权前，不得把生产域名无保护地公开。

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

当前应用尚未提供用户账户、租户隔离和逐用户密钥保险箱；管理令牌控制的是整套部署共享的模型配置。因此本版本只适合受控演示或内部小范围验收，不适合直接作为公开多用户法律服务。正式部署必须启用 Deployment Protection。演示只使用虚构材料；即使后续绑定自定义域名，也必须先确认该域名同样受保护。

## 0. 生成离线发布包

在项目根目录执行：

```bash
./scripts/package-release.sh <version>
```

脚本在 `dist/` 下生成 `lexflow-production-<version>.tar.gz` 和同名 `.sha256` 文件，只进行本地归档，不连接或上传到任何部署平台。解压后先核对 SHA-256，再按下文配置数据库、私有对象存储和生产 Secret。

```bash
cd dist
shasum -a 256 -c lexflow-production-<version>.tar.gz.sha256
```

## 1. 部署到 Vercel Services

1. 在 Vercel 项目设置中将 Framework Preset 设为 `Services`，项目根目录保持仓库根目录。
2. 连接 Neon，确认生产环境存在 `DATABASE_URL`。生产或 Vercel 环境缺少该变量时，后端会拒绝以临时 SQLite 启动。
3. 在受控终端中使用生产 `DATABASE_URL` 执行 `alembic -c backend/alembic.ini upgrade 0018_pocket_handoffs`，并用 `current` 确认唯一 head。
4. 创建 Private Blob 并连接到项目，确认生产环境存在 `BLOB_READ_WRITE_TOKEN`，设置 `STORAGE_PROVIDER=vercel_blob`。
5. 配置后端 Secret：`LEXFLOW_ACCESS_TOKEN`、`ADMIN_SETTINGS_TOKEN`、`API_KEY_ENCRYPTION_SECRET`；两个访问口令均不得少于 24 个字符，加密主密钥必须是有效 Fernet Key。配置普通变量：`LEXFLOW_ENV=production`、`ALLOW_LOCAL_AI_FALLBACK=false`、`LLM_PROVIDER=deepseek`、`DEEPSEEK_MODEL=deepseek-chat`、`LEXFLOW_SEED_DEMO=false`、`NEXT_PUBLIC_API_BASE=/api`。
6. 启用 Vercel Authentication/Deployment Protection。未登录请求 `/api/cases` 不得返回业务数据。
7. 从项目根目录执行生产部署。部署完成后先验收 `/api/health`，再由管理员进入 `/settings/ai`，填写管理口令和 DeepSeek API Key，点击“保存并检测”。
8. 使用小于 4 MB 的单份虚构材料完成上传、脱敏、原件下载和单个分析工作单元验收。Vercel Functions 的服务器上传限制不适合大文件；大文件应在后续版本改为 Blob 客户端直传。

生产密钥只保存在 Vercel Secret、Neon 加密字段和管理员的安全备份中。不得把根目录 `.env.local`、`.vercel/`、本地数据库、浏览器记录或生产凭据放入发布包。

## 2. Render 备用部署方案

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
8. Render 容器启动时先执行 `alembic upgrade head`，再启动 Uvicorn。全新 Blueprint 可直接初始化；已有生产数据库仍须先按下方 Runbook 备份、迁移并验证到 `0018_pocket_handoffs`，不要把首次自动升级当作备份替代品。
9. 部署完成后，确认 `https://<render-service>.onrender.com/health` 返回正常结果。

## 1.1 PostgreSQL 迁移

当前迁移链只有一个 head：`0018_pocket_handoffs`，顺序为 `0001_baseline` → … → `0011_issue_quality` → `0012_legal_reasoning_engine` → `0013_llm_gateway` → `0014_skill_audit` → `0015_legal_research_intelligence` → `0016_skill_execution_policy_audit` → `0017_evidence_artifacts` → `0018_pocket_handoffs`。迁移命令应在 Render 后端实例或使用同一 `DATABASE_URL` 的受控终端中执行，工作目录为 `/app`。生产 Runbook 使用明确 revision，避免未来新增 migration 后旧 Runbook 意外越过已验证边界。

### 全新 PostgreSQL

```bash
cd /app
alembic -c alembic.ini upgrade 0018_pocket_handoffs
alembic -c alembic.ini current
```

预期当前版本为：

```text
0018_pocket_handoffs (head)
```

### 已有 MVP 1 PostgreSQL

先使用 Render 的数据库备份功能，或在可访问数据库的安全终端执行：

```bash
pg_dump "$DATABASE_URL" --format=custom --file=lexflow-before-mvp2.dump
```

确认备份完成后，检查数据库尚未登记 Alembic 版本：

```bash
cd /app
alembic -c alembic.ini current
```

如果没有输出版本，并且数据库中已经存在 MVP 1 的业务表，执行：

```bash
alembic -c alembic.ini stamp 0001_baseline
alembic -c alembic.ini upgrade 0018_pocket_handoffs
alembic -c alembic.ini current
```

不要对已有业务表直接运行 `upgrade 0001_baseline`。`0001_baseline` 用于描述旧结构；线上旧库通过 `stamp` 登记该版本，真正的数据结构修改从 `0002` 开始。

### 验证

```bash
alembic -c alembic.ini current
alembic -c alembic.ini heads
```

另外在 PostgreSQL 中确认：

```sql
SELECT version_num FROM alembic_version;
SELECT original_filename, mime_type, processing_status, storage_provider
FROM documents
ORDER BY id
LIMIT 20;
SELECT material_version, material_digest, fact_version, issue_version, analysis_version,
       report_version, report_digest
FROM cases
ORDER BY id
LIMIT 20;
SELECT material_version, fact_version FROM case_facts ORDER BY id LIMIT 20;
SELECT fact_version, issue_version FROM case_issues ORDER BY id LIMIT 20;
SELECT material_version, fact_version, issue_version, analysis_version, report_version FROM ai_outputs ORDER BY id LIMIT 20;
SELECT indexname FROM pg_indexes
WHERE tablename IN (
  'documents', 'fact_sources', 'redaction_records', 'redaction_items',
  'legal_research_runs', 'legal_support_plans', 'legal_support_slots', 'legal_search_queries', 'legal_source_records',
  'issue_legal_citations', 'legal_reasoning_snapshots', 'reasoning_claims',
  'reasoning_elements', 'reasoning_fact_links', 'reasoning_issue_nodes'
)
ORDER BY tablename, indexname;
```

`alembic current` 与 `SELECT version_num` 均必须显示 `0018_pocket_handoffs`。另外确认 `ai_execution_logs` 的 Skill 版本、输入输出摘要和复核状态字段，以及法律支撑计划与槽位表、法规排序审计字段、五张法律推理表、案件回收站与争点质量字段、脱敏、类案研究、分析及报告版本谱系表和索引完整。

### 回滚边界

回滚 0014/0013/0012、保留 0011 争点质量：

```bash
cd /app
alembic -c alembic.ini downgrade 0011_issue_quality
alembic -c alembic.ini current
```

该操作会删除 `legal_reasoning_snapshots`、`reasoning_claims`、`reasoning_elements`、`reasoning_fact_links` 和 `reasoning_issue_nodes` 及其中全部法律推理快照。只有在应用已回滚到不读取 Legal Reasoning Engine 表的兼容版本时才能执行。

只回滚 0011、保留 0010 案件生命周期：

```bash
cd /app
alembic -c alembic.ini downgrade 0010_case_lifecycle
alembic -c alembic.ini current
```

该操作会删除 `cases.claims`、`cases.defenses`、`cases.procedural_posture` 以及 `case_issues.issue_type`、`case_issues.elements_json`、`case_issues.burden_of_proof_json`。执行前必须确认应用已回滚到不读取争点质量字段的兼容版本，并接受这些字段中的数据被删除。

只回滚 0010、保留 0009 类案研究：

```bash
cd /app
alembic -c alembic.ini downgrade 0009_case_retrieval
alembic -c alembic.ini current
```

该操作会删除 `cases.deleted_at`、`cases.deleted_from_status` 和回收站索引。执行前必须确认回收站为空；否则已删除案件会重新出现在普通案件列表。只有在应用同步回滚到不读取案件生命周期字段的版本时才能执行。

继续回滚 0009、保留 0008 法律研究：

```bash
cd /app
alembic -c alembic.ini downgrade 0008_legal_research
alembic -c alembic.ini current
```

该操作会删除四张类案研究表及其中全部检索、候选案例、人工决定和排名数据。只有在应用同步回滚到不依赖类案研究的版本时才能执行。

只回滚 0008、保留 0007 脱敏元数据：

```bash
cd /app
alembic -c alembic.ini downgrade 0007_redaction_metadata
alembic -c alembic.ini current
```

该操作会删除 `legal_research_runs`、`legal_search_queries`、`legal_source_records` 和 `issue_legal_citations` 及其中全部法律研究数据。只有在应用同步回滚到不依赖法律研究表、且启动 guard 与 0007 兼容的版本时才能执行。

继续回滚 0007、保留 0006 报告版本谱系：

```bash
cd /app
alembic -c alembic.ini downgrade 0006_report_version_lineage
alembic -c alembic.ini current
```

该操作会删除 0007 新增的脱敏策略、错误、材料版本、canonical entity、风险和检测方式字段，以及相关索引和 offset 约束。只有在应用同步回滚到兼容 0006 的版本时才能执行。

只回滚 0006、保留 0005 分析版本谱系：

```bash
cd /app
alembic -c alembic.ini downgrade 0005_analysis_version_lineage
alembic -c alembic.ini current
```

该操作会删除 `cases.report_version`、`cases.report_digest` 和 `ai_outputs.report_version`。只有在应用同步回滚到不依赖报告版本谱系的 0005 兼容版本时才能执行；已有报告输出本身不会被删除。

继续回滚 0005、保留 0004 工作流版本谱系：

```bash
cd /app
alembic -c alembic.ini downgrade 0004_workflow_version_lineage
alembic -c alembic.ini current
```

该操作会删除 `cases.analysis_version` 和 `ai_outputs.analysis_version`。只有在应用同步回滚到不依赖分析版本谱系的 0004 兼容版本时才能执行；已有分析输出本身不会被删除。

继续回滚 0004、保留 0003 的脱敏表：

```bash
cd /app
alembic -c alembic.ini downgrade 0003_demo_redactions
alembic -c alembic.ini current
```

该操作会删除案件、事实、争点和 AI 输出上的 W1 版本谱系字段。只有在应用同步回滚到不依赖这些字段的 0003 兼容版本时才能执行；downgrade 不会恢复升级前已被回填或覆盖的业务语义。

继续回滚 0003、保留 0002 的 Document 字段与 `fact_sources`：

```bash
cd /app
alembic -c alembic.ini downgrade 0002_mvp2_documents_fact_sources
alembic -c alembic.ini current
```

该操作会删除 `redaction_records`、`redaction_items` 及其中全部脱敏版本数据。只有在确认不需要保留这些数据，并且应用同步回滚到兼容 0002 的版本时才能执行。

从当前 head 回滚 0012 至 0002，恢复到 MVP 1 baseline：

```bash
cd /app
alembic -c alembic.ini downgrade 0001_baseline
alembic -c alembic.ini current
```

该操作除删除案件生命周期、类案研究、法律研究、脱敏元数据、报告、分析与工作流版本谱系字段和脱敏表外，还会删除 `fact_sources` 及 Document 新字段。只有在确认不需要保留这些数据、已完成备份，并且应用同步回滚到只依赖 MVP 1 schema 的版本时才能执行。

## 1.2 生产迁移到 0016 Runbook

以下步骤适用于生产 PostgreSQL 从未登记 Alembic 的 MVP 1 结构，或从迁移链上的任一旧 revision 升级到当前唯一 head `0018_pocket_handoffs`。执行人必须同时具备 Render 服务管理权限、数据库备份权限和数据库连接权限。整个迁移窗口内不要进行其他应用或数据库部署。

### 步骤 1：备份生产 PostgreSQL

**前置条件**：确认 `DATABASE_URL` 指向生产 PostgreSQL，并在安全终端中操作；不要把连接串写入仓库或聊天记录。

优先使用 Render 数据库页面提供的快照或备份。如果使用命令行，执行：

```bash
mkdir -p migration-backups
pg_dump "$DATABASE_URL" --format=custom --no-owner \
  --file="migration-backups/lexflow-before-mvp2-$(date +%Y%m%d-%H%M%S).dump"
pg_restore --list migration-backups/lexflow-before-mvp2-*.dump | head
```

只有 `pg_dump` 返回 0 且 `pg_restore --list` 能读取目录时才继续。若备份失败，立即停止，不得 stamp 或 upgrade；先检查磁盘空间、数据库权限和网络连接。

### 步骤 2：记录当前应用版本

**前置条件**：生产服务当前健康检查正常。

```bash
git rev-parse HEAD
git status --short
curl --fail --show-error "https://<render-service>.onrender.com/health"
```

把 commit SHA、Render 当前部署 ID、迁移时间和执行人记录到变更单。工作区必须干净；如 `git status` 有未提交内容，应改用仓库中的已发布 commit，不要从该目录部署。

### 步骤 3：暂停自动部署和业务写入

**前置条件**：已确定维护窗口并通知使用者。

在 Render 服务设置中暂时关闭 Auto-Deploy。停止前端操作，确保没有正在进行的案件创建、材料上传或人工复核。当前 MVP 没有维护模式时，应暂时限制前端访问，或短时停止 Web Service。

如果无法可靠阻止写入，不执行迁移。数据库迁移期间出现新写入会使备份恢复点与实际状态分叉。

### 步骤 4：只读审计生产 schema

**前置条件**：使用只读数据库账号；如只能使用所有者账号，脚本自身仍会开启只读事务。

```bash
cd backend
psql "$DATABASE_URL" -v schema_name=public \
  -f scripts/audit_production_schema.sql \
  | tee "../migration-backups/production-schema-before.txt"
```

确认 `missing_mvp1_table` 没有返回记录，且关键检查全部为 `t`。如果已经存在 `alembic_version`，先确认其值：如果是 `0018_pocket_handoffs`，不要重复 stamp 或 upgrade，转到步骤 7；如果是迁移链上的已知旧 revision，不要 stamp，继续执行步骤 6；如果是其他 revision、出现多个 revision 或结构包含未记录的手工改动，停止迁移并先做差异评审。

将线上结构与 `0001_baseline` 比对时，在**另一个临时 PostgreSQL 数据库**执行：

```bash
export DATABASE_URL="postgresql://.../lexflow_baseline_check"
cd backend
alembic -c alembic.ini upgrade 0001_baseline
psql "$DATABASE_URL" -v schema_name=public \
  -f scripts/audit_production_schema.sql \
  > ../migration-backups/baseline-schema.txt
```

对比两个审计文件中的表清单、字段明细、`column_signature`、索引和外键。也可分别执行 `pg_dump --schema-only --no-owner --no-privileges` 后使用 `diff -u`。允许的差异必须逐项记录；未解释差异会阻止 stamp。

### 步骤 5：登记 baseline

**前置条件**：生产库确认为未登记 Alembic 的 MVP 1 结构，备份和 schema 比对均通过。

```bash
cd /app
alembic -c alembic.ini current
alembic -c alembic.ini stamp 0001_baseline
alembic -c alembic.ini current
```

预期当前版本为 `0001_baseline`。`stamp` 不修改业务表。如果 `current` 原本已有版本，或 stamp 后不是该版本，立即停止，不运行 upgrade；先核查 `alembic_version` 和连接的数据库是否正确。

### 步骤 6：升级到 head

**前置条件**：应用写入已停止，当前版本已确认是 `0001_baseline` 至 `0011_issue_quality` 迁移链上的已知 revision；未登记 Alembic 的 MVP 1 旧库必须先完成步骤 5。

```bash
alembic -c alembic.ini upgrade 0018_pocket_handoffs
alembic -c alembic.ini current
```

预期为 `0018_pocket_handoffs (head)`。若命令失败，不要启动新版本应用，也不要反复执行未知状态的命令；先保存完整日志，运行只读审计确认事务是否已回滚。PostgreSQL DDL 在本迁移中应随事务回滚，确认版本仍为升级前已记录的 revision 后再定位错误。

### 步骤 7：验证迁移和回填

**前置条件**：`upgrade 0018_pocket_handoffs` 成功，或步骤 4 已确认数据库原本就在 `0018_pocket_handoffs`。

再次运行审计脚本，并执行：

```sql
SELECT version_num FROM alembic_version;
SELECT id, filename, original_filename, mime_type, processing_status,
       storage_provider, updated_at, uploaded_at, file_size, checksum, storage_key
FROM documents
ORDER BY id
LIMIT 100;
SELECT count(*) FROM fact_sources;
SELECT to_regclass('public.redaction_records') AS redaction_records_table,
       to_regclass('public.redaction_items') AS redaction_items_table;
SELECT count(*) FROM redaction_records;
SELECT count(*) FROM redaction_items;
SELECT column_name
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name IN ('redaction_records', 'redaction_items')
ORDER BY table_name, ordinal_position;
SELECT to_regclass('public.legal_research_runs') AS legal_research_runs_table,
       to_regclass('public.legal_search_queries') AS legal_search_queries_table,
       to_regclass('public.legal_source_records') AS legal_source_records_table,
       to_regclass('public.issue_legal_citations') AS issue_legal_citations_table;
SELECT count(*) FROM legal_research_runs;
SELECT count(*) FROM legal_search_queries;
SELECT count(*) FROM legal_source_records;
SELECT count(*) FROM issue_legal_citations;
SELECT count(*) FROM legal_support_plans;
SELECT count(*) FROM legal_support_slots;
SELECT id, material_version, material_digest, fact_version, issue_version
FROM cases ORDER BY id LIMIT 100;
SELECT id, case_id, material_version, fact_version
FROM case_facts ORDER BY id LIMIT 100;
SELECT id, case_id, fact_version, issue_version
FROM case_issues ORDER BY id LIMIT 100;
SELECT id, case_id, material_version, fact_version, issue_version
FROM ai_outputs ORDER BY id LIMIT 100;
SELECT tablename, indexname
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN (
    'redaction_records', 'redaction_items', 'legal_research_runs', 'legal_support_plans', 'legal_support_slots',
    'legal_search_queries', 'legal_source_records', 'issue_legal_citations'
  )
ORDER BY tablename, indexname;
SELECT conrelid::regclass AS table_name, conname, pg_get_constraintdef(oid)
FROM pg_constraint
WHERE connamespace = 'public'::regnamespace
  AND conrelid IN (
    'public.redaction_items'::regclass,
    'public.legal_research_runs'::regclass,
    'public.legal_search_queries'::regclass,
    'public.legal_source_records'::regclass,
    'public.issue_legal_citations'::regclass
  )
ORDER BY conrelid::regclass::text, conname;
```

确认 `version_num` 为 `0018_pocket_handoffs`，并确认 `ai_execution_logs` 包含 `skill_version`、`input_digest`、`output_digest` 和 `review_status`；法律支撑计划与槽位表、法规排序审计字段、五张法律推理表及既有版本谱系表和索引均存在。确认文件名、MIME、状态和时间回填符合规则，无法推断的 size/checksum/storage_key 为 `NULL`；已有案件的 `deleted_at` 必须为 `NULL`，迁移不得把现有案件移入回收站。对迁移前后各业务表执行 `SELECT count(*)`，记录数量并核对无意外减少。任何版本、结构或数据不一致都应停止部署并进入恢复流程。

### 步骤 8：部署应用

**前置条件**：数据库验证通过，待部署 commit 已通过 Sprint 1A.5 测试。

部署记录的 commit，确认 Render 构建日志中依赖安装成功。暂时保持 Auto-Deploy 关闭，以便出现问题时能够控制回滚。应用启动后先只访问健康检查，不立即开放前端写入。

应用本身不会执行 `create_all()`、动态补字段或隐式 migration。Render Docker 启动命令会显式运行 `alembic upgrade head`，随后 Uvicorn 的 revision guard 再确认数据库为 `0018_pocket_handoffs`；已有生产库仍应先完成第 6 步和备份验证，不依赖容器启动时首次发现迁移错误。

如果应用启动失败，优先保留数据库在 `0018_pocket_handoffs`，回滚到兼容该 schema 的前一个已验证应用 commit；不要在应用仍读取法律支撑计划、法律推理、类案研究或版本谱系字段时 downgrade 数据库。

### 步骤 9：冒烟测试

**前置条件**：`/health` 返回 200，后端日志无数据库字段错误。

按顺序验证：案件列表、新建虚构测试案件、移入回收站并恢复、材料上传、脱敏检测与确认、事实提取并采用事实版本、争点识别并采用争点版本、法规查询与来源审查、法律分析和最终报告。永久删除只能对专门创建的空白虚构案件测试。若生产配置为 `fake`，必须明确记录此次冒烟未验证真实法规 Provider；若配置为 `pkulaw`，只使用完全虚构案件，且不得在日志或变更单中记录 Token、完整请求或完整法规响应。随后检查：

```sql
SELECT id, version, fact_version, issue_version, review_status
FROM ai_outputs ORDER BY id DESC LIMIT 20;
SELECT id, case_id, action, object_type, created_at
FROM decision_traces ORDER BY id DESC LIMIT 20;
```

全部通过后恢复前端访问并重新开启 Auto-Deploy。若业务链路失败，保持维护状态，收集对应请求日志和数据库记录，再决定仅回滚应用还是执行完整数据库恢复。

### 步骤 10：恢复策略

**优先策略：应用回滚**。如果 0016 已成功且数据完整，但新应用有问题，部署兼容 `0018_pocket_handoffs` 的已验证 commit；不要删除新表或新字段。

如果必须回滚 0008 或 0007，使用 1.1 节的逐级 downgrade，并接受对应法律研究数据或脱敏元数据被删除。只有应用已同步回滚到兼容目标 revision 的版本时才能执行；当前应用的启动 guard 不接受 0007 或更早 revision。

**只回滚 0004** 仅适用于应用也将同步回滚到不依赖工作流版本谱系字段的 0003 兼容版本。该操作会删除这些字段，不会还原升级后的业务状态；执行前必须备份并确认没有代码继续读取它们：

```bash
cd /app
alembic -c alembic.ini downgrade 0003_demo_redactions
alembic -c alembic.ini current
```

**只回滚 0003** 仅适用于确认没有脱敏版本数据需要保留，且应用也将同步回滚到兼容 0002 的情况：

```bash
cd /app
alembic -c alembic.ini downgrade 0002_mvp2_documents_fact_sources
alembic -c alembic.ini current
```

**回滚到 MVP 1 baseline** 仅适用于确认没有 Sprint 1A、脱敏与版本谱系数据需要保留，且应用也将同步回滚到只依赖 MVP 1 schema 的情况：

```bash
cd /app
alembic -c alembic.ini downgrade 0001_baseline
alembic -c alembic.ini current
```

**备份恢复** 用于迁移造成数据不一致或 downgrade 无法修复的情况。先隔离错误数据库，创建新的空 PostgreSQL 实例，再使用：

```bash
pg_restore --clean --if-exists --no-owner \
  --dbname="$RESTORE_DATABASE_URL" migration-backups/lexflow-before-mvp2-*.dump
```

恢复后先做只读审计和数据计数，再将应用切换到恢复库。不要在原生产库上边写入边恢复。

### 自动化验证

仓库中的 `.github/workflows/mvp2-sprint1a5-validation.yml` 会启动 PostgreSQL 18 临时服务并执行 `pytest -q`。本地也可使用任意临时 PostgreSQL：

```bash
cd backend
export TEST_POSTGRES_URL="postgresql://postgres:postgres@127.0.0.1:5432/postgres"
python -m pip install -r requirements.txt
pytest -q
```

测试会自行创建并删除随机命名的临时数据库，不会修改 `TEST_POSTGRES_URL` 指向的管理数据库中的业务表。该账号必须具备 `CREATE DATABASE` 和 `DROP DATABASE` 权限。

## 2. 部署前端到 Vercel

1. 在 Vercel 中导入同一仓库。
2. 将 Root Directory 设置为 `frontend`。
3. 在 Vercel 项目环境变量中添加 `NEXT_PUBLIC_API_BASE`，值为 Render 后端地址，例如 `https://<render-service>.onrender.com`。
4. 部署后打开 Vercel 地址，确认首页能加载示例案件。

## 3. 后续私有对象存储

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
