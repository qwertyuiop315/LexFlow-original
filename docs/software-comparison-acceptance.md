# 软件作品技术比较验收记录

2026 年 12 月 16 日 · Windows AMD64 · Python 3.13.12 · 本地工作树

## 验收顺序与结论

| 优先级 | 验收目标 | 实现与核查位置 | 结果 |
| --- | --- | --- | --- |
| 最高 | 从报告回到双方原文，区分共享来源和具体表达 | `backend/app/services/software_p7/expression.py`、`frontend/app/software-comparison/page.tsx` | 已验证双栏定位、分类、归档、导出及复算。人工判断保留在复核记录中 |
| 最高 | 同一输入可以复查，漏检和未覆盖项可见 | `backend/scripts/verify_software_ranges.py`、`backend/tests/test_software_expression.py` | 已完成受控评测和回归。真实争议样本的泛化表现未验证 |
| 高 | 识别改名和部分字面量改写后的连续实现 | `software_p7/logic.py`、`software_p7/expression.py` | 支持有限规范化，存在短片段和低信息量片段漏检 |
| 扩展 | 缺少源码时提供可定位的派生线索 | `backend/app/api/software_tools.py`、`software_p7/bytecode.py`、`software_p7/native.py` | Java 单类、PE 和小端 ELF 已做功能验证。原生文件仅抽样 |

## 如何复核一条命中

1. 在 `/software-comparison` 上传两份源码，勾选“逻辑依赖分析”（`professional=true`）。有共同底稿时一并提交，未提交时无法排除未知上游。
2. 先检查解析覆盖、函数对应、调用关系、常量和返回值差异。再检查表达复核中的过滤数量和剩余片段。匹配只能提示核查同源的方向，不能确定传播方向或侵权。
3. 查看两侧起止行、片段指纹和上下文。记录功能目标、接口或标准约束、共同来源、可替代的具体表达或材料不足，并填写理由。分类由复核人选择，系统不自动认定表达的保护范围。
4. 导出后核对 Excel 的“表达复核”、复核记录和原件哈希，运行交付包内的离线核验。浏览器实测样例定位到 `fees.py` 第 2–5 行与 `other.py` 第 3–6 行，复算通过。

引擎保留参数对应关系，跳过注释，规范化标识符，保留字符串摘要。Python、JavaScript、TypeScript、Java 支持部分十六进制整数字面量归一化。每个窗口含 24 个词元，排除上游、重复及不同词元不足 10 个的窗口，合并连续命中。每侧最多索引 60,000 个窗口，展示最长的 32 段。覆盖不完整时须结合 `partial` 阅读。未验证控制流平坦化、加壳、字符串加密等复杂变换的恢复能力。

## 表达片段新版复测

`ranges-v2` 将 Java 类型标识符和普通标识符分别编号，避免改名后两类名称的编号相互干扰。24 词元门槛保持不变。对方法体仅包含临时变量交换两个数组元素的常见写法，单独统计过滤窗口。旧报告仍按 `ranges-v1` 复算。

| 固定输入 | 旧版 | 新版 |
| --- | ---: | ---: |
| Java 改名命中 | 33/42 | 42/42 |
| 已知上游正确扣除 | 42/42 | 42/42 |
| 无法评估 | 12/96 | 12/96 |
| 命中偏移不符 | 0 | 0 |
| 跨仓库同类算法触发候选 | 2/45 | 0/45 |

跨仓库样本取自 `TheAlgorithms/Java` 与 `williamfiset/Algorithms`，固定提交和 92 个文件的 SHA-256 见 `backend/tests/software_java_pairs.json`。46 组同名算法中，LinkedQueue 一侧没有足够长的窗口。旧版命中矩阵乘法累加式与快速选择的数组交换。两组样本参与过问题定位，属于回归集。跨仓库来源不能证明作者完全独立，也未排除共同上游，因此仅报告候选触发比例。该比例不能直接作为真实案件误报率。

另在 `backend/tests/test_software_controls.py` 中构造逆序对、零和区间、最长连续重复段三组不同算法实现。每组遍历长度 0 至 6、元素取 −1、0、1 的全部 1,093 个序列，双方输出一致。三组交叉比较均无命中，六份代码各自与自身比较均有命中。3,279 次输出核对仅对应三组代码。

将清单指定版本分别放在 `corpus/Java` 和 `corpus/Algorithms`，保留原始换行。使用下方复现步骤中的 Java 样本路径执行新旧对照。

```powershell
python backend/scripts/verify_software_ranges.py $env:LEXFLOW_REALWORLD --version ranges-v1
python backend/scripts/verify_software_ranges.py $env:LEXFLOW_REALWORLD --version ranges-v2
python backend/scripts/verify_software_pairs.py ./corpus
```

本轮相关回归 148 项通过。前端 `NEXT_PUBLIC_LOCAL_WORKBENCH=true` 构建通过。默认 standalone 打包在 Windows 创建符号链接时遇到 EPERM。

## 首轮基线的准确性和耗时（旧版）

| 任务 | 总数 | 真阳性 | 真阴性 | 误报 | 漏检 | 未评估 | 中位数 | P95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 九种语言的函数与重构受控用例 | 86 | 47 | 38 | 0 | 0 | 1 | 4.040 ms | 6.457 ms |
| Java 方法改名与上游扣除 | 96 | 33 | 42 | 0 | 9 | 12 | 2.145 ms | 6.185 ms |

第二组从 `backend/tests/realworld_p3.json` 指定提交的四份 Java 文件提取 48 个方法。每个方法生成两项任务，一项批量改名并移动一行，另一项额外提供原方法作为共同上游。先按 SHA-256 校验输入。修复 Windows 批处理的行号读取问题后，连续三轮计数一致。命中项均满足预设的一行偏移。

第二组覆盖率为 84/96（87.50%），可评估项准确率为 75/84（89.29%），精确率为 33/33（100%），召回率为 33/42（78.57%）。未评估项单列。负例仅检验已知上游扣除，未测独立作者实现同一需求的误报率。耗时按单个用例统计，不含网络、排队、前端及二进制反编译。两组任务不可合并计算产品准确率。

## 二进制验证

| 输入 | 实测 | 边界 |
| --- | --- | --- |
| JDK 编译的 Fee 和 Estimate 两个类 | CFR 恢复后命中 1 个方法、1 段表达 | 单个 `.class` 每侧最多 512 KiB，Java 堆上限 192 MiB，单次限时 15 秒 |
| Windows Python 可执行文件自比 | 12 对唯一伪代码摘要匹配 | 自比仅验证通路 |
| Linux cbor2 5.8.0 与 5.9.0 的 x86-64 扩展 | 两侧各尝试 12 个函数，各过滤 3 个过短结果，匹配 1 对 | 不代表版本间整体相似度 |

新版原生反编译每侧最多 8 MiB。两侧均不超过 1 MiB 时按函数地址顺序均匀抽取最多 12 个，限时 45 秒。任一侧超过 1 MiB 时，双方按 16 KiB 划分执行区域，均匀选取最多 12 个分区，每侧最多抽取 36 个函数，限时 120 秒。`scope.ranges` 记录相对地址区间，右端不含。恢复失败时仍可查看基础字节比较。

新版自比中，`ucrtbase.dll` 抽取 12/49 个分区，36 个函数中获得 31 份有效伪代码，唯一对应 29 对。`python313.dll` 抽取 12/235 个分区，36 个函数全部有效，唯一对应 36 对。自比只验证处理路径，不能推算不同编译版本的召回率。

## 静态还原与外部材料隔离

`ranges-v3` 增加 Java、Python、JavaScript、TypeScript 部分纯整数运算与双引号 ASCII 字符串拼接、转义的静态还原。单个表达式最多 512 字节，递归深度最多 8 层。动态调用、变量和超限运算保留原始结构。循环内多分支调度仅提示核查，普通状态机也可能触发。尚未实现任意控制流重建、加密字符串解密或自动脱壳。

固定样本复测中，42 项改名命中，42 项共同上游正确扣除，12 项无法评估。跨仓库 45 组可评估样本未触发候选，1 组无法评估。后端关联回归 153 项通过，1 项真实容器测试因本机缺少 Docker 跳过。工作进程输入输出、隔离专用模式及缺少容器时停止处理已验证。实际镜像构建和系统级隔离仍待验证。

软件作品技术比较 → 专项分析 → 外部材料隔离比较。该入口限本机访问，接收两份材料，仅下载专项 JSON，不写入案件。默认普通工作台仍可用。独立部署时可在启动后端前设置 `LEXFLOW_SOFTWARE_ISOLATED_ONLY=1`，此时软件比较与专项工具路由中的其他 POST 操作（包括归档与交付）均会被拒绝。该开关不覆盖其他业务路由。

```powershell
Set-Location backend
docker build -f software-isolation.Dockerfile -t lexflow-review:1 .
python -m pytest tests/test_software_isolation.py -q -rs
```

仅在真实容器用例通过后再接收外部材料。运行时使用本机预建镜像、非特权用户、禁网、只读根文件系统、128 MiB 临时空间、2 GiB 内存、2 个 CPU 和 64 个进程的限制。未挂载宿主目录。容器任务超时或输出超过 2 MiB 时停止处理。上传表单在进入容器前由 Web 服务接收，部署端仍需限制请求体和请求频率。

## 百万行分批比较与并发验收

2026 年 12 月 16 日在 Windows、Python 3.13.12 上使用本地 PyTorch 2.11.0+cu126 安装目录。排除超过单文件限额的 2 个文件，读取 2,139 个 Python 文件，单侧 1,038,622 个物理行，包含注释、空行。每批按相对路径排序，最多 256 个文件、1,536 KiB，右侧追加一条注释作为对照。通过临时回环 HTTP 服务运行基础比较，逐批校验双方输入摘要、报告摘要、文件数、行数及词元相似度。

| 指标 | 优化前 | 优化后独立复跑 |
| --- | ---: | ---: |
| 首次完成 | 17/27 | 27/27 |
| 40 秒超时 | 10 | 0 |
| 校验通过的单侧行数 | 637,651 | 1,038,622 |
| 批次请求耗时合计（含超时） | 781.39 秒 | 62.92 秒 |

将 Python 函数名匹配时的行首空白限制在本行，避免对被遮蔽的长文档字符串反复跨行扫描。两轮输入摘要逐批一致，原先完成的 17 批报告摘要全部一致。优化后未复用旧结果，未触发拆分。单批中位数 2.41 秒，P95 为 2.74 秒，服务进程与子进程 RSS 加总采样峰值约 392.4 MiB，可能重复计入共享页。请求耗时不含打包及服务启动。

单侧 2 个文件未完成语法解析，1,146 个文件达到指纹数量上限。各批独立比较，未测跨批调用关系、全仓单次上传或完整专业分析。普通接口容量保持不变。

1、2、4、8、1 个客户端依次并发提交不同的小文件。各轮成功 1 个，其余分别有 0、1、3、7、0 个收到 HTTP 429。该结果验证单进程限流和恢复，未测多账户鉴权、排队吞吐或多进程部署。

在已配置后端依赖的环境中运行以下命令。脚本只读取本地可信源码目录，结果路径须为新文件。遇到 504 时最多按文件二分 5 层，父批次只计耗时。相同版本和机器上可以加 `--resume 上次结果.json`，按双方 ZIP 摘要复用可信记录。性能前后对照应分别全量运行。

```powershell
python -m pip install -r backend/requirements-software-scale.txt
python backend/scripts/benchmark_software_scale.py E:/Miniconda/Lib/site-packages/torch scale-run.json
```

## 复现步骤

在已安装项目后端及测试依赖的环境中，从项目根目录运行。可选反编译工具独立安装，评审包不含这些工具。Java 用例需要 JDK。CFR 文件在调用前按 `bytecode.py` 固定的 SHA-256 校验。

```powershell
python -m pip install -r backend/requirements-software.txt -r backend/requirements-software-p7.txt
python -m pip install --target .local-tools/software-native -r backend/requirements-software-native.txt
New-Item -ItemType Directory -Force .local-tools/software-binary
Invoke-WebRequest 'https://repo.maven.apache.org/maven2/org/benf/cfr/0.152/cfr-0.152.jar' -OutFile .local-tools/software-binary/cfr-0.152.jar
```

将清单指定提交的源码根目录传给评测脚本，保留清单中的相对路径和原始换行。评审包 `verification` 下的两份 JSON 包含逐项结果。

```powershell
$env:LEXFLOW_REALWORLD = (Resolve-Path ./realworld-tech-comparison).Path
python backend/scripts/verify_software_ranges.py $env:LEXFLOW_REALWORLD
python -I -B backend/app/services/software_p6/runner.py --professional
Push-Location backend
$files = Get-ChildItem tests/test_software*.py
python -m pytest @($files.FullName) tests/test_counsel.py tests/test_evidence_cards.py tests/test_content_matters.py -q -rs
Pop-Location
```

本次相关回归通过 143 项，前端生产构建通过。复跑时检查跳过项，尤其是依赖 JDK、CFR 和 Windows 原生环境的测试。该结果只覆盖列出的套件。
