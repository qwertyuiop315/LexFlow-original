# LexFlow

[下载最新源码](https://github.com/qwertyuiop315/LexFlow-original/archive/refs/heads/main.zip) · [CPU 模型与演示素材](https://github.com/qwertyuiop315/LexFlow-original/releases/download/v2026.10.23/LexFlow-original-models-media-20261023.zip) · [Windows 安装说明](LOCAL-WINDOWS.md)

源码与大文件分开发布。解压两份 ZIP，把资源包中 `LexFlow-workbench/` 下面的文件按相对路径合并到源码根目录，与 `frontend/`、`backend/` 同级。已有完整本地环境时保留原模型、数据库与上传目录，更新源码后重新构建前端。

## 工作区

- 企业法务从 [核验任务](frontend/components/ContentMatterWorkspace.tsx) 发起视频比对、仿声或换脸核验。执业律师可从待确认列表继续审阅。切换视图沿用同一批案件与记录，两个入口共用访问权限。
- 工作台按最近活动排序。案件管理可按阶段、承办人、状态和关键词筛选。未提交的新建案件仅缓存在当前标签页的内存里，刷新、锁定或关闭会清空。
- 检测报告支持逐帧定位、双模型时间线、人工复核及导出。文书起草可选择已确认的记录，归档后可在「法律文书 → 案件文书」按案号或文件名找回。
- AI 法律案例地图支持跨区域搜索和案例详情链接。实时更新不可用时仍可查阅内置目录。
- [接手一件事](#接手一件事手机作数)：手机「作数」扫码，把已经脱敏的材料加密交到电脑上，看完写意见，再加密送回手机。

## 本地运行

Windows 本地运行说明见 [LOCAL-WINDOWS.md](LOCAL-WINDOWS.md)。当前本地版本内置图像 / 视频检测、AASIST 音频反欺骗及 PP-OCRv4 扫描件识别，采用真实 ONNX 模型与 FastAPI 后端。检测原件、模型结果和人工复核保存在本机，可导出 PDF / ZIP 证据包并归档到案件。双击 `启动本地工作台.cmd` 即可打开。

案件管理与法律文书内置 7 组有官方来源的 AI 纠纷资料和 6 类文书，支持将真实检测及视频二创比对记录带入取证方案、证据目录与法律研判。原件、模型结果、客户事实和参考案例分别留存；生成文书归入“文书归档”，重新打开后可继续修改并导出 PDF / DOCX。AI 法律案例地图位于主导航。当前本地法律检索使用经来源快照校验的 18 条法规条文及 7 组案例资料；文书和类案对照采用来源规则辅助，外部法律语言模型按需要另行配置。

LexFlow 是面向律师团队的可审计法律 AI 工作系统，覆盖材料脱敏、事实与争点确认、法律依据核验、类案比较、逐争点分析、法律意见书发布和法律记忆沉淀。

系统默认把 AI 产物视为待复核草稿。只有律师明确确认的事实、争点、法规来源、类案和分析意见才能进入正式版本链；所有人工采用、修改、驳回和发布动作均保留输入摘要、版本与决策记录。

当前版本适合受控内部环境和部署级口令保护的验收场景。公开多用户服务仍需补充用户身份、租户隔离与对象级授权。

## P1 现场 AI 案件

新增“新建 AI 案件”入口，支持粘贴新的案件事实并同时上传 PDF、DOCX、TXT 材料。该流程不会读取预设案例结果，按以下顺序处理现场输入：

1. 创建案件并保存原始输入和上传材料。
2. 自动运行 `fact_extraction`，生成案件摘要、主体、关键事实、时间线、待确认事实和置信度。
3. 人工一键确认或按需修改、驳回事实；全部处理后手动运行 `issue_identification`，避免连续确认动作触发重复模型调用。
4. 争点识别按案件类型校验法律问题句式、争点类型、构成要件、举证责任、关联事实和数量上限；不合格 AI 输出会使工作单元失败，要求重新生成或人工创建，不会直接进入后续研究。
5. 人工可一键确认 AI 争点或按需修改、删除、新增；争点采用后自动创建法律研究草稿和争点级查询，但仍需人工确认查询、审查来源并发布正式研究版本；随后系统按争点数量创建独立的 `legal_analysis` 工作单元。
6. 每个分析工作单元都可生成新版本，并记录对应的事实版本、争点版本、生成时间和输入快照。
7. 对分析执行接受、修改、驳回或补充材料后重新分析；所有人工操作写入决策记录。
8. 仅使用当前已确认事实、已确认争点和已批准分析生成结构化法律分析报告。

### 真实 LLM 配置

后端统一通过 LLM Gateway 调用模型，支持 OpenAI、Claude、智谱 GLM、DeepSeek 和 Kimi/Moonshot。业务模块不直接依赖 Provider；所有结构化输出均经过服务端 Schema 校验，并记录不含案件正文的调用审计元数据。

```bash
export OPENAI_API_KEY="你的服务端密钥"
export OPENAI_MODEL="gpt-4o-mini"
```

使用智谱 AI 时改为：

```bash
export LLM_PROVIDER="glm"
export ZHIPU_API_KEY="你的智谱服务端密钥"
export ZHIPU_MODEL="glm-4-flash-250414"
```

本地演示默认允许 `ALLOW_LOCAL_AI_FALLBACK=true`：未配置模型密钥时，页面会明确标记“本地备用解析”。生产环境建议设置 `ALLOW_LOCAL_AI_FALLBACK=false`，这样缺少密钥、模型调用失败或结构化输出连续校验失败时，工作单元会显示“失败”并允许人工重新运行，而不会静默替换为备用结果。

未配置密钥或模型调用暂时不可用时，系统会明确显示“备用解析”，并根据新输入材料动态生成基础结构，方便本地走通流程；它不会把预设示例答案作为新案件的主逻辑。

`legal_research` 与 `case_retrieval` 均支持 `verified_catalog` 本地官方资料 Provider；Windows 启动器默认使用它并禁止虚构案例回退。另支持北大法宝法规与案例 MCP；外部真实模式会校验服务端工具和返回字段，调用失败时不会回退为虚构案例。`fake` Provider 仅供明确配置的自动化测试使用。

它完整跑通：

创建案件 → 上传材料 → 文档解析 → 证据结构化 → AI 法律分析 → 文书初稿生成 → 人工修改 → Decision Trace 记录 → Legal Memory 知识沉淀 → 相似案件复用提示。

## P0 最小闭环

案件详情页默认进入“工作流”，围绕以下标准链路组织工作单元：

材料理解 → 事实结构化 → 争点识别 → 法律检索 → 类案分析 → 综合论证 → 文书生成 → 人工复核 → 知识沉淀。

- 事实支持 AI 提取、人工接受、修改、驳回，并按“已确认 / 待确认 / AI 提取”展示。
- 争点支持 AI 建议、人工确认、分析中、已完成，以及新增、修改、删除。
- 法律分析以核心结论、风险等级、主要理由、支持依据、反方观点、不确定事项、下一步证据和 AI 置信度的结构化形式展示。
- 每次人工接受、修改、驳回、复核和知识沉淀都会写入决策记录，保留 AI 原始版本、人工版本与修改原因。
- 仅已批准的工作单元可生成候选法律记忆，候选项可批准沉淀、修改后沉淀或忽略。法律记忆库只展示已批准沉淀的内容。

案件管理模块还支持：案件编号、类型、承办人和阶段登记；带日期与优先级的待办提醒；人工工作记录；案件跟进记录及下一步行动安排。

## 技术栈

- Backend: FastAPI + SQLAlchemy + Alembic；本地默认 SQLite，生产环境使用 PostgreSQL
- Frontend: Next.js + React + Tailwind CSS
- LLM: 统一 Gateway 支持 OpenAI、Claude、智谱 GLM、DeepSeek 和 Kimi；未配置密钥时仅允许明确标记的本地演示模式
- Demo 数据: 内置 AI 生成图片著作权案、AI 专题案例集、法规资料与法律记忆

## 项目结构

```text
backend/
  app/
    main.py            应用入口：启动检查、跨域与访问口令中间件、注册路由
    api/               HTTP 层，每个文件对应一块业务，只处理参数、权限和响应
    services/          业务逻辑，不依赖 api/
      cases/           案件本身：新建、登记、回收站、工作台汇总、阶段
      work_units/      流程任务：建立、状态、人工复核
      facts/ issues/ analyses/ reports/
                       分析主线：事实、争点、逐项法律分析、意见书
      legal_research/ case_retrieval/ case_comparison/ legal_reasoning/
                       法律依据、类案检索与比较、受控推理
      llm/ versioning/ workflow/
                       模型调用、版本推进、流程状态
      pocket/          手机「作数」：移交、云端润色、法规库下发
      *.py             材料入库、脱敏、证据、知识沉淀、存储等，分工见 services/__init__.py
    presenters.py      把数据库对象整理成接口响应
    schemas.py         请求与响应的数据结构
    models.py          数据库表
    agents/            材料解析，以及事实、争点、分析等内容的生成
    skills/            带输入输出约束和审计的法律技能，及其运行环境
    mock/              演示案例、示例法规与法律知识
  alembic/             数据库迁移
  models/              本地识别模型
  scripts/ tests/
  main.py              Vercel 部署入口，把应用挂到 /api 下
frontend/
  app/                 页面
  components/          组件
  lib/                 接口调用与公用函数
deploy/ scripts/       部署配置、打包与本地启动脚本
```

一次请求的路径：`main.py` 注册的路由 → `api/` 取参数、校验权限 → `services/` 执行业务并读写 `models.py` → `presenters.py` 或 `schemas.py` 整理成响应。

## 启动后端

```bash
cd backend
uv sync --frozen --python 3.12
uv run alembic -c alembic.ini upgrade head
LEXFLOW_SEED_DEMO=true ALLOW_LOCAL_AI_FALLBACK=true \
  uv run uvicorn app.main:app --reload --port 8000
```

`alembic upgrade head` 会创建或升级数据库结构。当前仓库的 migration head 与应用要求均为 `0018_pocket_handoffs`。所有环境的 schema 都只由 Alembic 管理；应用本身不会执行 `create_all()`、动态补字段或隐式迁移。Uvicorn 启动时会检查 `alembic_version`，数据库 revision 不符合要求时会拒绝启动，因此必须先完成迁移，再启动应用。Render 的 Docker 启动命令会先显式执行 `alembic upgrade head`。

全新迁移后的数据库默认保持为空。只有显式设置 `LEXFLOW_SEED_DEMO=true` 时，应用启动才会尝试写入 Demo fixture；生产环境应保持未设置或设为 `false`。

## 启动前端

```bash
cd frontend
corepack enable
pnpm install --frozen-lockfile
pnpm dev
```

本地前端默认访问 `http://localhost:8000`。生产同域部署通过 `NEXT_PUBLIC_API_BASE=/api` 访问后端。

提交前跑 `pnpm lint`（类型检查）和 `pnpm test`（移交的加解密，和手机端用同一份对照数据核对）。`pnpm test:e2e` 会打开浏览器，从头到尾走一遍主要流程。

## 生成本地生产包

```bash
./scripts/package-release.sh 20260819
```

脚本只在本机生成 `dist/lexflow-production-<version>.tar.gz` 及对应 SHA-256，不执行上传。发布包会排除数据库、上传材料、环境文件、凭据、虚拟环境、依赖缓存、构建缓存、测试产物和历史截图，并在打包前扫描常见私钥与 Token 模式。

### 法律研究 Provider

法律研究默认使用确定性的 fake Provider，不发起真实网络请求：

```bash
LEGAL_RESEARCH_PROVIDER=fake
```

启用北大法宝时，以下变量只配置在后端私有环境中：

```bash
LEGAL_RESEARCH_PROVIDER=pkulaw
PKULAW_MCP_URL=https://apim-gateway.pkulaw.com/mcp-law-search-service/mcp
PKULAW_MCP_TOKEN=<token>
PKULAW_MCP_TIMEOUT_SECONDS=10
PKULAW_MCP_MAX_RESULTS=20
PKULAW_MCP_VERIFY_TLS=true
```

类案检索与法规检索使用独立 Provider。本地示例默认使用明确标注的 fake；生产环境在北大法宝账号开通案例智能语义搜索 MCP 权限后，按以下方式配置：

```bash
CASE_RETRIEVAL_PROVIDER=pkulaw
PKULAW_CASE_MCP_URL=https://apim-gateway.pkulaw.com/mcp-case-search-service
PKULAW_CASE_MCP_TOKEN=<token>
# 默认 auto：先通过 MCP tools/list 读取北大法宝实际公开的案例检索工具。
PKULAW_CASE_MCP_SEARCH_TOOL=auto
PKULAW_CASE_MCP_TIMEOUT_SECONDS=10
PKULAW_CASE_MCP_MAX_RESULTS=20
PKULAW_CASE_MCP_VERIFY_TLS=true
```

类案 Provider 使用北大法宝官方“案例智能语义搜索”服务和 `search_case` 工具，不会使用 `search_article`，也不会把法规结果转换为案例。工具缺失、配置缺失、返回字段不完整或调用失败都会明确失败，不会回退为虚构案例；真实候选进入后，LLM 仅在当前 MCP 返回集合内排序和比较，律师确认后才进入版本链。

`PKULAW_MCP_URL` 必须使用 HTTPS。`PKULAW_MCP_TOKEN` 和 `PKULAW_CASE_MCP_TOKEN` 可以填写原始 Token，也可以带一个 `Bearer ` 前缀；后端只在内存中规范化，不会把 Token 写入日志或前端。真实 Provider 配置缺失或调用失败时不会回退到 fake Provider。Token 不得提交到 Git；仓库中的 `backend/.env.example` 只保留空凭据接口。

### 内置案例集与外部服务验收

复制 `backend/.env.example` 为 `backend/.env.local`，只在本机填写模型和 MCP 凭据。生成 5 宗完整内部案例：

```bash
cd backend
uv run python scripts/seed_showcase.py --env-file .env.local
```

脚本只允许在非生产环境运行，使用内置研究资料与类案资料，不发起外部请求；每宗案件会形成材料、事实、争点、法规研究、类案、比较矩阵、分析和意见书正式版本。来源类型仍保留在技术审计信息中，重复执行不会新增重复数据。

使用完全虚构、无个人信息的探针验证 DeepSeek、北大法宝法规 MCP 和案例 MCP：

```bash
uv run python scripts/validate_external_integrations.py \
  --env-file .env.local \
  --output ../artifacts/provider-validation/summary.json
```

验收输出不会包含 API Key、Token、请求正文或完整法规/裁判文书。`artifacts/` 与 `.env.local` 均不会进入发布包。

### 文件存储

本地开发默认使用 `LocalStorageService`，文件写入 `UPLOAD_DIR`。生产环境必须把 `STORAGE_PROVIDER` 设为 `r2`、`s3` 或 `vercel_blob` 并配置私有对象存储；缺失持久化存储配置时应用拒绝启动。业务上传逻辑只依赖统一 `StorageService`，不会直接依赖 Cloudflare R2 SDK。

```bash
# 本地
STORAGE_PROVIDER=local
UPLOAD_DIR=./app/uploads

# Cloudflare R2 / S3 兼容存储
STORAGE_PROVIDER=r2
S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
S3_ACCESS_KEY_ID=<server-side-access-key>
S3_SECRET_ACCESS_KEY=<server-side-secret>
S3_BUCKET_NAME=lexflow-private
S3_REGION=auto
MAX_UPLOAD_SIZE_BYTES=20971520
```

存储桶必须保持私有。后端仅为下载生成最长 5 分钟的短期地址；密钥不得放入前端环境变量。当前仅接受扩展名、MIME 和文件签名相符的 PDF、DOCX、TXT 文件。对象键格式为 `cases/{case_id}/documents/{document_id}/{checksum}-{safe_filename}`，同名文件不会互相覆盖。

旧版 `legacy_local` 材料不会自动迁移，也不会生成不存在的对象地址；页面仍保留其已解析文本并显示兼容提示。

### 数据库迁移

查看迁移历史和当前版本：

```bash
cd backend
alembic -c alembic.ini history
alembic -c alembic.ini current
```

全新数据库直接执行：

```bash
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
```

当前代码预期 `current` 返回 `0018_pocket_handoffs (head)`。该值必须与启动检查 `backend/app/services/startup_checks.py` 里的 `EXPECTED_ALEMBIC_REVISION` 一致。

已有 MVP 1 SQLite 数据库必须先停止后端并备份：

```bash
cp data/lexflow.db "data/lexflow-before-mvp2-$(date +%Y%m%d-%H%M%S).db"
```

确认数据库中已经存在 `cases`、`documents`、`case_facts` 等旧表，并且尚未由 Alembic 管理后，执行：

```bash
alembic -c alembic.ini stamp 0001_baseline
alembic -c alembic.ini upgrade head
alembic -c alembic.ini current
```

`stamp` 只登记已有结构，不创建或修改现有表。不要对已有 MVP 1 数据库直接执行 `upgrade 0001_baseline`，否则会尝试重复创建表。

只回滚 0008 法律研究表、保留 0007 脱敏元数据：

```bash
alembic -c alembic.ini downgrade 0007_redaction_metadata
```

该操作会删除 `legal_research_runs`、`legal_search_queries`、`legal_source_records` 和 `issue_legal_citations` 及其中全部法律研究数据。只有在应用同步回滚到不依赖法律研究表、且启动 guard 与 0007 兼容的版本时才能执行。

继续回滚 0007 脱敏元数据、保留 0006 报告版本谱系：

```bash
alembic -c alembic.ini downgrade 0006_report_version_lineage
```

该操作会删除脱敏策略、错误、材料版本、canonical entity、风险和检测方式字段，以及 0007 新增的索引和 offset 约束。只有在应用同步回滚到兼容 0006 的版本时才能执行。

只回滚 0006 报告版本谱系字段、保留 0005 分析版本谱系：

```bash
alembic -c alembic.ini downgrade 0005_analysis_version_lineage
```

该操作会删除 `cases.report_version`、`cases.report_digest` 和 `ai_outputs.report_version`。只有在应用同步回滚到不依赖报告版本谱系的 0005 兼容版本时才能执行；已有报告输出本身不会被删除。

继续回滚 0005 分析版本谱系字段、保留 0004 工作流版本谱系：

```bash
alembic -c alembic.ini downgrade 0004_workflow_version_lineage
```

该操作会删除 `cases.analysis_version` 和 `ai_outputs.analysis_version`。只有在应用同步回滚到不依赖分析版本谱系的 0004 兼容版本时才能执行；已有分析输出本身不会被删除。

继续回滚 0004 工作流版本谱系字段、保留 0003 的脱敏表：

```bash
alembic -c alembic.ini downgrade 0003_demo_redactions
```

该操作会删除案件、事实、争点和 AI 输出上的 W1 版本谱系字段。只有在应用同步回滚到不依赖这些字段的 0003 兼容版本时才能执行；downgrade 不会恢复升级前已被回填或覆盖的业务语义。

继续回滚 0003 脱敏迁移、保留 0002 的 Document 字段与 `fact_sources`：

```bash
alembic -c alembic.ini downgrade 0002_mvp2_documents_fact_sources
```

该操作会删除 `redaction_records`、`redaction_items` 及其中全部脱敏版本数据。只有在确认不需要保留这些数据，并且应用同步回滚到兼容 0002 的版本时才能执行。

从当前 head 回滚 0014 至 0002，恢复到 MVP 1 baseline：

```bash
alembic -c alembic.ini downgrade 0001_baseline
```

该操作除删除法律研究数据、脱敏元数据、报告、分析与工作流版本谱系字段和脱敏表外，还会删除 `fact_sources` 和新增的 Document 字段。只有在确认不需要保留法律研究、脱敏与版本谱系数据、已完成备份，并且应用同步回滚到只依赖 MVP 1 schema 的版本时才能执行。

API 文档：

- http://localhost:8000/docs
- http://localhost:8000/health

## 启动前端

另开一个终端：

```bash
cd frontend
npm install
npm run dev
```

访问：

- http://localhost:3000

## 运行 Demo

1. 打开 Dashboard。
2. 点击“打开 Demo”进入示例案件。
3. 默认停留在“工作流”，点击“运行 P0 标准工作流”。
4. 在“事实”接受、修改或驳回 AI 提取事实；在“争点”确认或补充争点。
5. 在“分析”查看结构化结论，并填写修改原因后接受、修改、驳回或补充材料重跑。
6. 返回“工作流”，批准任一待人工复核的工作单元并生成候选知识。
7. 批准沉淀后，在“法律记忆库”查看已沉淀条目；在“决策记录”查看完整时间线。

## 案件管理

1. 在“案件”页面登记案件基础信息、承办人、阶段和首次跟进日期。
2. 打开案件详情，在“案件管理”区维护编号、阶段、下一步行动和下次跟进日期。
3. 在“待办提醒”中新增待办，勾选后即可标记完成。
4. 在“工作记录”中沉淀沟通、材料核验和研究工作。
5. 在“案件跟进”中记录本次进展，保存后会同步更新案件阶段、下一步行动和下次跟进日期。

## 接手一件事（手机「作数」）

「作数」是安卓应用，替人记着别人答应过的事：退押金、发工资、退款。对方没兑现，想请人帮忙看时：

1. 帮手在工作台打开“接手一件事”，求助的人用手机扫二维码。真名和号码在手机上已经换成代号，加密以后才发出来。
2. 两边屏幕显示同样的四位数字，才打开材料。
3. 帮手看完写意见、改稿子、引法条、列要补的材料，加密发回手机，可以发多次。需要长期办理时，可以“转成案件”，脱敏后的内容这时才存进工作台。
4. 点“结束”，服务器上的密文和浏览器里的密钥都删掉。忘了点，密文 72 小时后也会自动删，密钥在下次打开这一页时删。

服务器只转交密文，看不到内容。加密写在 `frontend/lib/handoff.ts`，和手机端的 `android/core/handoff` 必须一致，改了要用 `contracts/handoff-vector.json` 核对。

### 让手机连得上

后端平时只对本机开放，手机连不上。要在本地试，让手机和电脑连同一个 Wi-Fi，再让后端对局域网开放。开放以后，同一个网络里的人都能访问后端，所以要同时设一个访问口令（英文和数字）；网页第一次打开会问，手机不用填。

```bash
cd backend
LEXFLOW_ACCESS_TOKEN="自己定的口令" uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

用启动脚本的，先停掉正在运行的服务，再设两个变量启动。macOS：

```bash
LEXFLOW_BACKEND_HOST=0.0.0.0 LEXFLOW_ACCESS_TOKEN="自己定的口令" bash scripts/start-local-vision.sh
```

Windows（PowerShell）：

```powershell
$env:LEXFLOW_BACKEND_HOST = "0.0.0.0"; $env:LEXFLOW_ACCESS_TOKEN = "自己定的口令"
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start-local-windows.ps1
```

电脑上仍然用 `http://localhost:…/handoff` 打开网页：浏览器只在 localhost 和 https 地址下允许网页加密。二维码里的地址会自动填好；系统问要不要放行网络连接时，选允许。部署到公网时用 https 地址，不用另外设置。

## 已实现 API

- `POST /cases`
- `GET /cases`
- `GET /cases/{case_id}`
- `PATCH /cases/{case_id}/management`
- `GET /cases/{case_id}/work-records`
- `POST /cases/{case_id}/work-records`
- `GET /cases/{case_id}/todos`
- `POST /cases/{case_id}/todos`
- `PATCH /todos/{todo_id}`
- `GET /cases/{case_id}/follow-ups`
- `POST /cases/{case_id}/follow-ups`
- `POST /cases/{case_id}/documents/upload`
- `GET /cases/{case_id}/documents`
- `GET /documents/{document_id}/download-url`
- `GET /documents/{document_id}/download`
- `DELETE /cases/{case_id}/documents/{document_id}`
- `POST /cases/{case_id}/workflow/run-evidence`
- `POST /cases/{case_id}/workflow/run-analysis`
- `POST /cases/{case_id}/workflow/run-draft`
- `POST /cases/{case_id}/workflow/run-risk`
- `POST /cases/{case_id}/workflow/run-demo`
- `POST /cases/{case_id}/traces`
- `GET /cases/{case_id}/traces`
- `POST /memory/from-trace/{trace_id}`
- `GET /memory`
- `GET /cases/{case_id}/memory-recommendations`
- `GET /cases/{case_id}/workflow/events`
- `GET /cases/{case_id}/workspace`
- `GET /cases/{case_id}/work-units`
- `GET /work-units/{work_unit_id}`
- `POST /cases/{case_id}/work-units/{work_unit_id}/run`
- `POST /cases/{case_id}/workflow/run-standard`
- `POST /cases/{case_id}/work-units/{work_unit_id}/review`
- `GET /cases/{case_id}/facts`
- `POST /facts/{fact_id}/review`
- `GET /cases/{case_id}/issues`
- `POST /cases/{case_id}/issues`
- `PATCH /issues/{issue_id}`
- `POST /issues/{issue_id}/action`
- `DELETE /issues/{issue_id}`
- `POST /ai-outputs/{output_id}/review`
- `POST /work-units/{work_unit_id}/memory-candidate`
- `POST /memory/{memory_id}/decision`
- `POST /pocket/handoffs`
- `GET /pocket/handoffs/{session}`
- `DELETE /pocket/handoffs/{session}`
- `PUT /pocket/handoffs/{session}/case`
- `GET /pocket/handoffs/{session}/advice`
- `POST /pocket/handoffs/{session}/advice`
- `POST /pocket/assist/polish`
- `GET /pocket/knowledge`
- `GET /pocket/knowledge/files/{path}`

## 替换真实 LLM

当前 AI 能力位于 `backend/app/agents/`。后续接入真实模型时，可以保持 API 不变，只替换 agent 内部实现，例如：

- `research_agent.py` 接入法律检索或 RAG
- `draft_agent.py` 接入文书生成模型
- `risk_agent.py` 接入证据缺口检查模型

这样前端和数据结构可以继续复用。
