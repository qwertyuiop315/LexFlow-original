# 证据卡、软件比较与律师建议

工作台里这三块的用法、接口和限制。总览见 [workbench.md](workbench.md)，AI 生成来源分析见 [services/ai-origin](../services/ai-origin/README.md)。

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

可选解析器依赖见 `backend/requirements-software.txt`，可在项目根目录以运行后端的 Python 执行 `python -m pip install -r backend/requirements-software.txt`，用 uv 的话在 `backend/` 里执行 `uv sync --group software`。新报告使用 Tree-sitter 的函数体节点序列、函数调用边和文件间调用边，分别计算扣除上游后的集合交并比。函数体按结构去重，直接调用仅识别简单标识符，模块依赖仅统计双方函数定义均能唯一定位的跨文件调用。目录名变化会影响模块匹配。出现解析失败时保留基础指纹并列出缺失文件，结构比例显示不适用。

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

- `/binary` 接收 `left` 和 `right`，每份不超过 8 MiB。对 PE 和小端 ELF 可执行区域测量不同 64 字节块和内容窗口的交并比。块至少含 8 种字节，内容窗口按起始字节和摘要采样，每个区域至多取 8192 次命中。格式或架构不同、样本不足时相应比例为空。两份 `.class` 使用 CFR 反编译比较，每份限 512 KiB。同架构原生文件可设 `decompile=true` 抽样比较伪代码，任一侧超过 1 MiB 时对双方分区抽样。均不运行上传程序。安装和实测见[软件作品技术比较验收](software-comparison-acceptance.md)。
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
