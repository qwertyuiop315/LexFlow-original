# LexFlow

[下载最新源码](https://github.com/qwertyuiop315/LexFlow-original/archive/refs/heads/main.zip) · [CPU 模型与演示素材](https://github.com/qwertyuiop315/LexFlow-original/releases/download/v2026.10.23/LexFlow-original-models-media-20261023.zip) · [Windows 安装说明](LOCAL-WINDOWS.md)

源码与大文件分开发布。解压两份 ZIP，把资源包中 `LexFlow-workbench/` 下面的文件按相对路径合并到源码根目录，与 `frontend/`、`backend/` 同级。已有完整本地环境时保留原模型、数据库与上传目录，更新源码后重新构建前端。

## 工作区

- 企业法务从 [核验任务](frontend/components/ContentMatterWorkspace.tsx) 发起视频比对、仿声或换脸核验。执业律师可从待确认列表继续审阅。切换视图沿用同一批案件与记录，两个入口共用访问权限。
- 工作台按最近活动排序。案件管理可按阶段、承办人、状态和关键词筛选。未提交的新建案件仅缓存在当前标签页的内存里，刷新、锁定或关闭会清空。
- 检测报告支持逐帧定位、双模型时间线、人工复核及导出。文书起草可选择已确认的记录，归档后可在「法律文书 → 案件文书」按案号或文件名找回。
- AI 法律案例地图支持跨区域搜索和案例详情链接。实时更新不可用时仍可查阅内置目录。

## 检测证据卡与复核

检测完成后，在结果页选择「查看指标、证据卡与判断边界」。服务端重新核对原件和检测结果哈希，再生成规则报告。卡片分开列出观测、可支持的说法和不能判断的事项；定位示例不能替代完整采样时间线。证据卡是派生解释，不修改检测分数，也不是法律结论。

在「内容核验任务」中，对新归档记录可回看原件、选择复核建议，并采纳、不采纳或要求补充。可选的「让模型建议复核顺序」只发送匿名类别标记，由模型在服务端预设建议中选择；不发送文件、客户事实或哈希，也不接受模型生成的数值和自由结论。无密钥、调用失败或输出不合规时使用规则版本。

新归档记录只有在当前解释版本被明确采纳后，才能随该任务生成文书。后来驳回不会修改旧文书，但会阻止后续使用。既有归档记录保持原有复核语义，不自动补写历史采纳决定。

### 证据卡 AI 建议接口（v1）

`POST /v1/evidence-artifacts/{artifact_id}/advice` 使用**已归档证据 ID**，不是检测 run ID。沿用工作区访问口令机制。前端按钮显式调用；旧 `/evidence-artifacts/{artifact_id}/explanation-suggestion` 地址仍可用。

请求示例：`{"strategy":"ai"}`。可选 `expected_result_sha256` 传检测结果哈希（不是解释哈希），版本不符返回 409，非法字段返回 422。`strategy:"rules"` 明确禁用模型调用。

返回 `api_version`、`mode`（`rules` / `llm_selected` / `rule_fallback`）及完整 `explanation`。返回建议不等于采纳；复核时仍提交 `explanation.sha256` 和 `explanation.tip` 到既有复核接口。

扩展点：`backend/app/services/evidence_advice.py` 的 `AdviceProvider.select(AdviceSignals)`。默认适配 LexFlow LLM Gateway；新适配器仅接收匿名布尔标记 `comparison`、`inconclusive`，返回 JSON 字符串如 `{"tip":"limits"}`，不可用时抛出 `AdviceUnavailable`。允许的 `tip` 为 `source`、`limits`、`locate`；额外字段或非法选择回退到规则，不接受自由生成的事实或指标。

## 软件作品技术比较

### GitHub 来源与统一中间表示

`POST /software-comparisons` 使用 multipart/form-data。作品 A 从 `left` 文件和 `left_url` 链接中选一项，作品 B 使用 `right` 或 `right_url`。可选上游使用 `baseline` 或 `baseline_url`。提供 `case_id` 才归档。`POST /software-comparisons/cases/{case_id}/search` 同样接受 `left_url` 或 `left`。

```powershell
curl.exe -F "left_url=https://github.com/jonschlinkert/is-number" -F "right_url=https://github.com/jonschlinkert/is-odd" http://127.0.0.1:8785/software-comparisons
```

支持公开 GitHub 仓库首页、`.git` 后缀、`/tree/分支或标签`、`/commit/提交号`。`tree` 后的全部路径视为版本名。仅获取该提交的 ZIP 快照，不执行代码，不展开子模块。归档记录实际仓库、请求版本、提交 SHA 与原始 ZIP 的 SHA-256。默认分支会变化，复核时请使用报告中的 commit 链接。原件请另行留存。私有项目、单文件链接、超出范围的仓库请改用本地文件或选定模块的 ZIP。

v4 报告保留词元指标，并通过 Tree-sitter 在上游将不同语言的函数体映射成统一的 IR v1。条件、循环、调用、返回、常见运算符和字面量等节点经归一化后使用同一套结构比较和上游扣除逻辑。`ir_pairs` 最多展示 8 组对应函数，双栏定位到原始声明行。未建模的语言特性、类型和字面量差异会影响判断。相同 IR 无法证明运行语义相同。历史候选检索仍基于原件哈希和词元摘要。

本机工作台进入「软件作品技术比较」或 `/software-comparison`。后端按需加载同级 `os/src/os_compare_agent/analyzer.py`，例如 `E:\LexFlow-original` 对应 `E:\os`。其他目录可在启动后端前设置 `$env:LEXFLOW_OS_ROOT='D:\projects\os'`。请使用可信的 OS 项目目录。缺少引擎时仍可查看已归档的报告。

上传两份 UTF-8 源码或 ZIP，可选第三份共同上游。支持 `.c .h .cc .cpp .cxx .hh .hpp .rs .py .java .go .cs .js .jsx .mjs .ts .tsx`。每份材料最多 8 MiB，ZIP 最多 1024 项，源码最多 256 个、总计 4 MiB、单个 512 KiB。跳过 `.git`、`node_modules`、`target`、`build`、`vendor`、`third_party`、`__MACOSX`、`.venv`、`dist` 和 `__pycache__`。比较服务在独立子进程内并行分析各份材料，每份限时 40 秒，每个后端进程同时接收一组比较。

有 OS 引擎时沿用其窗口参数和 C、C++、Rust 归一化规则。其他语言使用本地词法规则。默认同级 OS 项目缺失时自动使用本地规则，窗口为 9 个词元，每文件最多 400 个不同指纹。显式指定的引擎路径失效时比较接口会提示配置错误。每个指纹按原文件行号定位首次出现的位置。分别从两侧集合扣除上游指纹后计算交集大小除以并集大小。双向覆盖率分别以两侧剩余指纹集合大小为分母，分母为空时显示不适用。文件匹配按剩余共有指纹数量展示前 12 对。短片段、跨语言语法、模板和指纹数量上限均可能影响结果，请结合原件复核。

默认只返回报告。选择案件会保存待复核的报告、路径、函数名和哈希，源码原件请自行留存。报告 SHA-256 按移除顶层 `sha256` 后的 JSON 计算，使用 Python `json.dumps` 的 `sort_keys=True, ensure_ascii=False, separators=(',', ':')` 和 UTF-8 编码。下载的排版文件有独立的字节内容。

### 软件结构分析与复核

可选解析器依赖见 `backend/requirements-software.txt`，可在项目根目录以运行后端的 Python 执行 `python -m pip install -r backend/requirements-software.txt`。新报告使用 Tree-sitter 的函数体节点序列、函数调用边和文件间调用边，分别计算扣除上游后的集合交并比。函数体按结构去重，直接调用仅识别简单标识符，模块依赖仅统计双方函数定义均能唯一定位的跨文件调用。目录名变化会影响模块匹配。出现解析失败时保留基础指纹并列出缺失文件，结构比例显示不适用。

### 本案检索、依赖与资源

选择案件并上传作品 A 后可检索最近 100 份待复核或已确认的有效软件归档。按原件哈希去重，最多列出 10 项候选。新归档为每份材料保存按哈希排序最小的 256 个指纹。估计相似度使用两份摘要并集的前 256 项，统计双方都有的比例。未扣上游，旧记录或参数不同的记录仅比较原件 SHA-256。检索不写入新档案，正式比较需要重新提供原件。

ZIP 内识别 `package.json`、`requirements.txt`、`pyproject.toml`、`Cargo.toml`、`go.mod` 中的常见直接依赖写法。按名称比较，单清单最多 128 KiB，合计 1 MiB，最多记录 1000 个名称。报告还列出许可文件路径、包许可名称和各源文件前 80 行的 SPDX 线索。解析结果用于核对材料，授权范围、实际使用版本和传递依赖需另行验证。

ZIP 内的常见图片、HTML、CSS、SCSS 和字体按非空文件的 SHA-256 去重，扣除上游后列出最多 20 对。每份项目限 256 个资源、单个 2 MiB、合计 8 MiB。资源只按字节比较，重新编码或压缩可能导致无法匹配。资源和清单均独立于源码相似度。

双栏预览仅在本次比较响应中提供，报告和文书均不存储片段。归档后可由模型根据匿名标记选择复核顺序，模型不可用时使用规则建议。人工采纳后可生成案件证据说明，记录复核意见、解释版本及校验值，作为派生文书附件保存。驳回后须重新采纳才能生成新附件，之前的历史附件保留。

### 软件来源线索（报告 v5）

新增 `lineage` 和 S9 证据卡。原有词元、IR v1 分数保持独立。新指标按 A、B 各自扣除共同上游后的不同指纹计算交并比。函数结构保留可识别的形参位置、变量重复关系和字面量。局部语法子树覆盖部分控制结构、返回、赋值和调用。二者要求至少 12 个 IR 词元。Winnowing 在归一化函数体中按 12 个词元组成片段，每 5 个连续片段选最小哈希，定位至函数首行。优先调用 `os_compare_agent.minhash`，缺失时使用等价本地实现。每份快照每组最多保存 4096 个不同指纹，解析失败或超限时结构比例显示不适用。

同一粗略结构在两侧各有一种不同的精细表示时，列出差异样本。参数绑定仅为语法启发式，不进行作用域解析、语义等价证明或完整 Git 祖先追踪。相同 GitHub 提交、相同原件哈希与结构对应分别报告。样本过短、缺少上游、同形算法均需人工复核。旧报告沿用旧证据卡，复核时不追加入库后的新分析。

### 软件作品增强分析（可选）

在软件作品技术比较页勾选「增强分析」，或向原比较接口的表单传入 `advanced=true`。默认关闭。新增结果仅存入当前报告的 `advanced` 字段并参与哈希，证据卡为 S10–S13。独立进程每份快照限时 25 秒，失败时保留基础报告并显示错误。无需数据库迁移。

- Git 谱系仅在两侧均为公开 GitHub 仓库时读取，每侧由固定提交回溯最多 100 条公开提交记录。根据父提交边查找已知路径总长度最短的共同提交。超出窗口时仅保留已知父提交编号。时间线使用提交者时间，不能认定代码首次出现或作者身份。
- CFG 记录函数内分支、循环和返回等边，DFG 记录可达定义与变量使用位置。仅比较含分支的 CFG 和至少两条边的 DFG。按结构去重、扣除用户上游后计算交并比，复杂语句、解析失败或超限可能导致比例不适用。每份最多 1024 个函数，每个函数最多 192 个节点。未建模跨函数传播、指针别名、完整作用域和动态分派。
- 开源库来自本地 pnpm 已安装包的部分 JavaScript 文件。在仓库根目录运行 `python backend/app/services/software_p0/library.py` 可根据本机安装内容重建索引。报告记录索引摘要、包版本和文件 SHA-256。仅对 .js、.jsx、.mjs 文件进行基线比对，精确匹配只从 CFG 和 DFG 排除。片段候选使用 24 词元窗口的采样指纹，需至少 4 个命中且覆盖基线文件一半的采样指纹，每份最多展示 40 个候选。

### 软件专项分析

软件作品技术比较页的「专项分析」提供三个仅限本机的 POST 接口，共用 `/software-comparisons/tools` 前缀。结果可下载为 JSON，独立于原检测与归档流程。所有表单使用 multipart/form-data。

- `/binary` 接收 `left` 和 `right`，每份不超过 8 MiB。对 PE 和小端 ELF 可执行区域测量不同 64 字节块和内容窗口的交并比。块至少含 8 种字节，内容窗口按起始字节和摘要采样，每个区域至多取 8192 次命中。格式或架构不同、样本不足时相应比例为空。两份 `.class` 使用 CFR 反编译比较，每份限 512 KiB。同架构原生文件可设 `decompile=true` 抽样比较伪代码，任一侧超过 1 MiB 时对双方分区抽样。均不运行上传程序。安装和实测见[软件作品技术比较验收](软件作品技术比较验收.md)。
- `/isolated` 接收两份上传文件和 `mode`（`source`、`class` 或 `native`），仅使用预建离线容器。普通入口仍按原配置运行。隔离专用部署和验证方式见验收记录。
- `/history` 接收重复的 `case_ids` 字段（1–50 个），以及源码 `left` 或公开仓库 `left_url`。在所选案件最近 10000 份可用软件报告中检索，排除已删除及最新复核驳回记录。每进程在内存中缓存原件哈希及每侧至多 256 个抽样指纹，重启后按需重建。候选重新核验报告摘要，返回最多 30 个结果。抽样未扣除上游，需原件复比。
- `/calibration` 接收 `samples`，UTF-8 CSV，最大 1 MiB、10000 条。表头 `project,pair,split,score,label`。同一项目仅能在 train 或 test 其中一组，pair 全局唯一。每组至少各 10 个正负样本。用同一检测指标的 0–1 分数与人工同源标签，在训练组最大化平衡准确率，同分选较高阈值。独立验证组报告精确率、召回率、误报率与 Wilson 区间。不会自动应用阈值，不能换算侵权概率。

### 本地语义检索与独立复验

软件比较页勾选「本地代码语义模型」或在比较表单传 `semantic=true`。默认关闭。CPU 子进程限时 45 秒，解析或推理失败时保留基础结果。每份快照取前 48 个函数体至少 8 字节的函数，按函数体内容去重，扣除本次采到的上游完全相同函数体。每个函数取前 16 KiB、最多 192 个词元。768 维向量取均值并归一化，按余弦值贪心选取最多 8 对位置不重复的候选，写入 `semantic` 字段和 S14 证据卡。即使分数较低也可能入选，候选仅用于复核。

模型 `jinaai/jina-embeddings-v2-base-code` 固定版本 `516f4baf13dec4ddddda8631e019b5737c8bc250`。在仓库根目录 `.local-tools/software-model` 或环境变量 `LEXFLOW_CODE_MODEL` 指定的绝对目录放置 `onnx/model_quantized.onnx` 和 `tokenizer.json` 两个文件，去掉 `onnx/` 子目录。权重目录不随 Git 提交。解析器与模型依赖分别见 `backend/requirements-software.txt` 和 `backend/app/services/software_p2/requirements-semantic.txt`。运行前核对 `semantic.py` 中固定的 SHA-256。推理不联网。

技术报告区的「下载离线复验包」生成包含报告 JSON、离线工具和说明的 ZIP。请另行保存原件和报告 SHA-256。复验方解压后按 `README.txt` 运行 `python -I -B verify.py report.json A.zip B.zip --expected <独立取得的报告摘要>`。比较时若有上游需再传第三份原件。基础复算仅需 Python 3.11+，使用 `--models` 复算语义候选时需要上述依赖和权重。复验结果不覆盖 AST、调用图、Git 历史和人工判断，不能替代数字签名。

## 律师建议与初稿

从 `/counsel` 选择案件，或在软件作品比较、媒体核验中采纳解释后进入。勾选证据，填写立场、当事人、事实和目标，确认核验计划后可编辑备忘录、律师函、起诉状或答辩状。未选证据时仅分析录入材料。离开页面前请导出 Word，初稿不会自动保存。核验附页含内部信息，仅供律师审阅。

独立路由 `backend/app/api/counsel.py` 通过 `GET /counsel/cases/{case_id}` 读取已采纳证据。`POST /counsel/advice`、`/counsel/draft`、`/counsel/review` 依次分析、起草和检查，最后一步支持导出。若证据或分析版本过期，返回 409，请重新核验后再生成。模块不写案件库，不向外部模型发送材料，不检索法规或类案。

`backend/app/services/counsel.py` 的 `SOURCES` 记录本地规则参考版本。`legal-skills` 提供初步分析和出稿前审查思路，`legal-document-assistant` 提供四类文书的分阶段起草流程，`Law` 的 `references/evidence-gap-diagnostic-standard.md` 提供证据缺口诊断和补强顺序。只适配上述规则，未运行第三方脚本。回归测试见 `backend/tests/test_counsel.py`。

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
    agents/
      document_parser.py
      evidence_agent.py
      research_agent.py
      draft_agent.py
      risk_agent.py
      decision_trace.py
      legal_memory.py
      similarity_search.py
    services/
      storage.py
      document_files.py
    mock/
      labor_law_rules.json
      ai_generated_image_case.txt
      sample_memory.json
    main.py
    models.py
    schemas.py
    database.py
frontend/
  app/
    cases/
    memory/
  components/
  lib/
```

## 启动后端

```bash
cd backend
uv sync --frozen --python 3.12
uv run alembic -c alembic.ini upgrade head
LEXFLOW_SEED_DEMO=true ALLOW_LOCAL_AI_FALLBACK=true \
  uv run uvicorn app.main:app --reload --port 8000
```

`alembic upgrade head` 会创建或升级数据库结构。当前仓库的 migration head 与应用要求均为 `0017_evidence_artifacts`。所有环境的 schema 都只由 Alembic 管理；应用本身不会执行 `create_all()`、动态补字段或隐式迁移。Uvicorn 启动时会检查 `alembic_version`，数据库 revision 不符合要求时会拒绝启动，因此必须先完成迁移，再启动应用。Render 的 Docker 启动命令会先显式执行 `alembic upgrade head`。

全新迁移后的数据库默认保持为空。只有显式设置 `LEXFLOW_SEED_DEMO=true` 时，应用启动才会尝试写入 Demo fixture；生产环境应保持未设置或设为 `false`。

## 启动前端

```bash
cd frontend
corepack enable
pnpm install --frozen-lockfile
pnpm dev
```

本地前端默认访问 `http://localhost:8000`。生产同域部署通过 `NEXT_PUBLIC_API_BASE=/api` 访问后端。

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

当前代码预期 `current` 返回 `0019_review_tables (head)`。该值必须与应用启动 guard 的 `EXPECTED_ALEMBIC_REVISION` 一致。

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

## 替换真实 LLM

当前 AI 能力位于 `backend/app/agents/`。后续接入真实模型时，可以保持 API 不变，只替换 agent 内部实现，例如：

- `research_agent.py` 接入法律检索或 RAG
- `draft_agent.py` 接入文书生成模型
- `risk_agent.py` 接入证据缺口检查模型

这样前端和数据结构可以继续复用。
