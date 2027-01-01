# 工作台 LexFlow

给律师和法务用的案件工作台：材料脱敏、事实与争点确认、法律依据核验、类案比较、逐项分析、意见书和法律记忆。LexFlow 手机端的服务端和「接手一件事」页面建立在它上面。

系统把模型写出来的内容都当草稿。只有人确认过的事实、争点、法条、类案和分析才能进入正式版本；采用、修改、驳回和发布都留下输入摘要、版本和理由。

目前适合自己用或小范围内部使用，靠一个部署级口令保护。要公开给多人用，还得补上用户身份、数据隔离和逐项授权。

## 里面有什么

- **案件**：登记、阶段、承办人、待办、工作记录和跟进；删除先进回收站。
- **证据工具**：图片和扫描件认字、图片与视频的生成痕迹检测、仿声检测、视频二创比对、人物与目标定位、AI 生成来源分析、软件作品技术比较。默认都在本机运行，原件、结果和人工复核一起留存，可以导出 PDF、ZIP 或归档到案件。
- **研究资料**：法规与类案检索、知识库、法律记忆、模型评测、AI 法律案例地图。
- **法律文书**：从已确认的记录起草，归档后可以继续修改，导出 PDF 或 DOCX。
- **律师建议与初稿** 支持[按软件争点检索和复核法源](evidence-and-software.md#软件争点研究)。对照支持和相反材料，起草分析备忘录、律师函、起诉状或答辩状。证据更新时可[保留改稿并反查已生成的对外文书](lawyer-guide.md)。
- **[接手一件事](#接手一件事)**：接收 LexFlow 手机端扫码送来的材料，写好意见送回手机。

企业法务和执业律师是两个入口，用的是同一批案件和记录。证据卡、软件比较和律师建议的用法和限制见 [evidence-and-software.md](evidence-and-software.md)。在全仓检索中还能[追踪一段代码的版本演变](evidence-and-software.md#追踪一段代码的版本演变)，再[逐项核对所选片段并引用到初稿](evidence-and-software.md#把演变位置加入本案复核)。

## 一件案子怎么走

1. 新建案件，粘贴事实，或上传 PDF、DOCX、TXT。
2. 提取摘要、主体、关键事实和时间线，由人确认、修改或驳回。
3. 识别争点。类型、构成要件、举证责任或关联事实不合格的结果直接判失败，不会往下传。
4. 争点确认后生成研究草稿。检索词、来源和类案都要人看过才能发布。
5. 每个争点单独分析，记下当时用的事实版本和争点版本。补了材料，旧结果会标成过期。
6. 只用当前已确认的内容生成意见书。人工改过的地方，可以沉淀成法律记忆，留给以后的案件参考。

## 跑起来

后端：

```bash
cd backend
uv sync --frozen --python 3.12 --group software
uv run --frozen --group software alembic -c alembic.ini upgrade head
LEXFLOW_SEED_DEMO=true ALLOW_LOCAL_AI_FALLBACK=true uv run --frozen --group software uvicorn app.main:app --reload --port 8000
```

表结构只由 Alembic 管理。启动时会核对版本，没升级就不启动。`LEXFLOW_SEED_DEMO=true` 写入示例案件，不设就是空库。接口说明在 <http://localhost:8000/docs>。

网页，另开一个终端：

```bash
cd frontend
corepack enable
pnpm install --frozen-lockfile
pnpm dev
```

打开 <http://localhost:3000>。网页默认访问 `http://localhost:8000`；和后端部署在同一个域名下时，设 `NEXT_PUBLIC_API_BASE=/api`。

Windows 上可以双击 `启动本地工作台.cmd`，安装步骤见 [local-windows.md](local-windows.md)。检测模型和演示素材不在仓库里，从[发布页](https://github.com/qwertyuiop315/LexFlow-original/releases/tag/v2026.10.23)下载资源包，按相对路径复制其中的模型和演示素材，保留当前代码和本地配置。

## 接手一件事

LexFlow 手机端的用户想请人帮忙看一件事时：

1. 复核人在工作台打开「接手一件事」，求助的人用手机扫二维码。真名和号码在手机上已经换成代号，加密以后才发出来。
2. 两边屏幕显示同样的四位数字，才打开材料。
3. 复核人先看手机查到了什么：初查结论、每张证据卡、话术提醒，还有材料是怎么到手的。截图、录屏、翻录会醒目地写明「不是原文件」。
4. 求助人同意带上原文件的，手机随后加密传来。工作台解开，先核对文件指纹，对得上才能点「用工作台复核」。
5. 复核人勾选要采纳的证据卡，定复核结论，再写意见、改稿子、引法条、列要补的材料，加密发回手机，可以发多次。
6. 需要长期办理时，可以「转成案件」，脱敏后的内容这时才存进工作台。
7. 点「结束」，服务器上的密文、复核时存下的原文件和检测记录，还有浏览器里的密钥都删掉。忘了点，服务器上的 72 小时后也会自动删，密钥在下次打开这一页时删。

服务器只转交密文，看不到内容。加密写在 `frontend/lib/handoff.ts`，和手机端的 `android/core/handoff` 必须一致，改了要用 `contracts/handoff-vector.json` 核对（在 `frontend/` 里跑 `pnpm test`）。

原文件一份最大 30 MB，最多 5 份，密文按 1 MB 一段存在数据库里，和这次移交一起删。单次请求限得更小的平台传不了大文件，比如 Vercel 的函数最多收 4.5 MB。

### 深度复核

| 检查 | 哪些文件 | 用什么 |
| --- | --- | --- |
| 看画面 | 图片、视频 | 两个分开训练的模型各看一遍，视频抽 12 帧 |
| 给声音打分 | 录音、视频里的声音 | 仿声检测，约 4 秒听一段。只列分数，不参与结论 |
| 查标识和凭证 | 图片、视频、录音 | 来源分析服务 |

哪样没装、没跑成，页面写明原因，其他的照跑。结论按固定的规则定，写在 `frontend/lib/review-rules.ts`，不算总分，也不取平均：

- 文件里写明是 AI 生成：「写明是 AI 生成」。
- 有一项偏高：「有 AI 线索」。看画面要两个模型都偏高才算。
- 每一项都偏低：「没看出 AI 痕迹」。这不等于是真的。
- 其余都是「没法判断」，包括两个模型说法相反。

声音的分数不参与结论：拿 30 段公开的真人录音试过，22 段也得了 0.8 分以上，和合成语音分不开。

没找到标识、签名验证不通过、推测有隐形水印，都只列出来，不参与定结论。手机和工作台的结论不一样时，两边都留着，写明哪里不一样。复核人可以改结论，改了要写理由，理由一起送回手机。

复核要把解开的原文件存进这台工作台，点之前会问一次。不管哪一边先结束，还是到了时间，服务器都会把它们一起删，不用等这个页面打开；已经「转成案件」归档的留在案件里。

「转成案件」时，和脸、声音有关的事会直接落到「内容核验」任务，复核过的原文件和检测记录一起归档过去。没复核过的原文件不带：它只有密文在服务器上，不复核就不会存进工作台。

### 让手机连得上

后端平时只对本机开放，手机连不上。要在本地试，让手机和电脑连同一个 Wi-Fi，再让后端对局域网开放。开放以后，同一个网络里的人都能访问后端，所以要同时设一个访问口令；网页第一次打开会问，手机不用填。

```bash
cd backend
LEXFLOW_ACCESS_TOKEN="自己定的口令" uv run --frozen --group software uvicorn app.main:app --host 0.0.0.0 --port 8000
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

## 配置

都写在后端的环境变量里，模板是 `backend/.env.example`。密钥不进仓库，也不给前端。

### 大模型

所有调用走同一个网关，支持 OpenAI、Claude、智谱 GLM、DeepSeek 和 Kimi，返回结果都按约定的结构校验。

```bash
LLM_PROVIDER=glm
ZHIPU_API_KEY=你的密钥
ZHIPU_MODEL=glm-4-flash-250414
```

没配密钥时，本地默认用规则生成基础结构，页面标明「备用解析」。正式使用请设 `ALLOW_LOCAL_AI_FALLBACK=false`，这样没有密钥或调用失败会直接报错，不会悄悄换成备用结果。

### 法规和类案

| 取值 | 用途 |
| --- | --- |
| `verified_catalog` | 本地的官方资料，每条核对过来源快照。Windows 启动脚本默认用它 |
| `pkulaw` | 北大法宝的检索服务，需要自己的账号 |
| `fake` | 只给自动化测试用 |

法规用 `LEGAL_RESEARCH_PROVIDER` 选，类案用 `CASE_RETRIEVAL_PROVIDER` 选。接北大法宝：

```bash
LEGAL_RESEARCH_PROVIDER=pkulaw
PKULAW_MCP_URL=https://apim-gateway.pkulaw.com/mcp-law-search-service/mcp
PKULAW_MCP_TOKEN=你的令牌
CASE_RETRIEVAL_PROVIDER=pkulaw
PKULAW_CASE_MCP_URL=https://apim-gateway.pkulaw.com/mcp-case-search-service
PKULAW_CASE_MCP_TOKEN=你的令牌
```

外部服务缺配置、返回不完整或调用失败时直接报错，不会用示例内容顶替。

### 文件存储

本地默认存到 `UPLOAD_DIR`。正式环境必须用私有对象存储，没配好就不启动：

```bash
STORAGE_PROVIDER=r2
S3_ENDPOINT_URL=https://<account-id>.r2.cloudflarestorage.com
S3_ACCESS_KEY_ID=<access-key>
S3_SECRET_ACCESS_KEY=<secret>
S3_BUCKET_NAME=lexflow-private
S3_REGION=auto
```

`STORAGE_PROVIDER` 还可以是 `s3` 或 `vercel_blob`。只收扩展名、类型和文件头都对得上的 PDF、DOCX、TXT；下载地址最长五分钟有效。

### 示例案件和外部服务自检

写入 5 宗完整的示例案件，不联网，重复运行不会重复添加：

```bash
cd backend
uv run --frozen --group software python scripts/seed_showcase.py --env-file .env.local
```

用虚构内容试一次模型和北大法宝，结果里不含密钥和正文：

```bash
uv run --frozen --group software python scripts/validate_external_integrations.py --env-file .env.local --output ../artifacts/provider-validation/summary.json
```

## 数据库升级和回滚

先停机并[备份工作台](workspace-backup.md)，再按[迁移说明](deployment.md#数据库升级和回滚)在副本验证 `0030_case_ids`。启用律所模式的实例请保留原 `LEXFLOW_FIRM_KEY`。成员权限、材料授权与文书复核见[律师操作指南](lawyer-guide.md)。

## 打包和部署

```bash
./scripts/package-release.sh 20261227
```

在 `dist/` 生成压缩包和校验文件，不上传。数据库、上传材料、环境文件、凭据和缓存都不会打进去，打包前还会扫一遍常见的密钥格式。

- 云端部署：[deployment.md](deployment.md)
- 本地视觉模型：[local-vision.md](local-vision.md)

## 代码怎么分

```text
backend/app/
  main.py            启动检查、跨域和口令、注册路由
  api/               取参数、查权限、给响应，每个文件管一块业务
  services/          业务逻辑，不依赖 api/，分工见 services/__init__.py
  agents/ skills/    生成事实、争点、分析等内容，以及输入输出约束和审计
  presenters.py      把数据库对象整理成响应
  schemas.py         请求和响应的结构
  models.py          数据库表
  data/              官方资料、法规库和剧本
backend/alembic/     数据库升级脚本
backend/models/      本地识别模型
frontend/app/        页面
frontend/components/ 组件
frontend/lib/        接口调用和公用函数
deploy/ scripts/     部署、打包和本地启动
```

一次请求依次经过：`main.py` 的路由、`api/`、`services/`，最后由 `presenters.py` 或 `schemas.py` 整理成响应。
