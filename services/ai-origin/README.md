# AI 生成来源分析 · 本地多媒体、中文与代码核验

[发布验收记录](RELEASE.md)包含外部评测、混合文本测试、资源开销及关闭方式。中文与代码分数保留实验用途。

入口在「证据工具 → AI 生成来源分析」。支持三种方式。默认纯本地。中文正文可另行[授权片段复核](CLOUD.md)，按次并行调用私有服务或 Sapling。

- **文本与代码**。粘贴中文或上传单个 UTF-8 文件。支持按自然行与源码函数定位。[实验评测与复现](TEXT-CODE.md)记录了样本、误差和禁用的评分方式。

- **上传原件**。静态 PNG、JPEG、WebP 上限 16 MiB 和 2000 万像素，MP4、WebM 视频上限 200 MiB，MP3、WAV 音频上限 50 MiB。服务根据文件头和容器特征检查格式，不能保证完整解码。仅调用本地 AICheck，不自动启动模型推理。
- **引用检测记录**。需开启 `LEXFLOW_LOCAL_VISION=true`。在原媒体工作台完成检测后，从最近 100 条工作台记录中选择已完成项。指定案件后仅显示该案已归档且未删除的检测项。独立核验仍可访问工作台共享记录。支持前述格式和大小范围。选择案件不触发归档。

## 结果与复核

`POST /runs` 提交 `operation_id` 以及 `material_id` 或 `record_id` 二选一。主后端校验检测记录摘要，向独立服务发送原件与结构化测量值。独立服务校验原件哈希、媒体类型和任务范围。`GET /records` 列出候选，`GET /runs/{id}/original` 复核原件后提供回放，`GET /runs/{id}/report` 导出可离线打开和打印的 HTML。三个端点均在原来源分析前缀下。原件和检测记录仍由原工作台维护，独立服务使用临时副本。来源工具失败时可返回 `partial`，保留已核对的模型记录。

报告按凭证、元数据、模型记录分栏，保留检测器版本、分数、排除原因、时间与摘要。视频定位到采样时间和原帧编号，播放器按时间跳转，浏览器解码精度可能影响画面。音频选择窗口后播放相应区间。双模型在同一帧分别达到 0.8 及以上和 0.2 及以下时标记分歧。语音高低分窗口相交时提示重叠部分。有效时长为有分数窗口的时间并集，除以总时长得到有效时长占比。模型阈值尚未完成业务盲测，生成覆盖率保留为空。画面检测不评价音轨。

[真实音频报告](examples/audio-review.html) · [配套 JSON](examples/audio-review.json)。样本为 AICheck 固定提交下的 `audio_gpt-4o-mini-tts.mp3`。报告不内嵌原件。HTML 中的结果摘要指向规范化 JSON，复核方法见下文。请保留下载的原始 JSON，避免重新序列化导致浮点数表示改变。

## 部署与关闭

当前 Windows 机器已安装服务虚拟环境和约 22 MiB 的 AICheck。新机器上需单独安装，下列命令从项目根目录执行。Python 需 3.11 或更高版本。WSL Ubuntu 需要 Python 3、libseccomp.so.2、timeout、Git、Rust 工具链、C 编译器、make 和 Perl。构建需要联网，AICheck 子进程禁止建立网络连接。其他发行版可通过 LEXFLOW_AIC_DISTRO 指定。

```powershell
python -m venv .local-tools/ai-origin/env
.local-tools/ai-origin/env/Scripts/python.exe -m pip install -r services/ai-origin/requirements.txt
wsl -d Ubuntu -- bash -lc 'set -e; dest="$PWD/.local-tools/ai-origin"; src=$(mktemp -d); git clone https://github.com/MatrixA/aicheck.git "$src"; cd "$src"; git checkout --detach 407b055f69c688fbbfc71f8834e24fd0fa55b8b4; CARGO_PROFILE_RELEASE_OPT_LEVEL=1 CARGO_PROFILE_RELEASE_STRIP=true cargo build --locked --release -j 4; cp target/release/aic "$dest/aic"; cd "$dest"; sha256sum aic | cut -c1-64 > aic.sha256'
```

完成原工作台自身的环境安装后运行 `scripts/start-local-windows.ps1`。启动脚本将随机凭据仅交给服务与主后端。设置 `$env:LEXFLOW_ORIGIN_DISABLED='1'` 后启动可停用此模块。服务只启动一个 worker，绑定 127.0.0.1 的 8791 端口。引擎校验失败或端口被占用时不应影响其他业务。主后端不导入检测库。

## 数据流与复核

浏览器通过 `/api/v1/ai-origin` 访问 capabilities、materials 和 runs，支持状态、结果、取消。主后端沿用工作台访问控制，按可选 `case_id` 复核案件存在状态。当前权限粒度为工作台和案件，没有独立的个人账号权限。临时材料从主后端流式传入，客户端不能指定服务器路径。服务凭据在本次工作台运行期间有效。尚未连接正式材料库的短期读取凭据。

独立 SQLite 与媒体缓存位于 `.local-tools/ai-origin/data`。原图缓存按登记大小限制在 512 MiB，最多 8 个活动任务。服务启动及运行期间每约 10 分钟清理超过 24 小时的已结束记录和无引用过期图片。关机期间不会执行清理。重启时未完成的本地任务重新排队。

报告的 `source_sha256` 对应上传字节，`raw_sha256` 对应 AICheck 标准输出，`engine_sha256` 对应本地二进制。`result_sha256` 对应移除该字段后用 Python `json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()` 得到的字节。摘要可核对一致性，未提供独立时间戳或数字签章。原始引擎输出只保留摘要。离线信任验证可能受限。无返回信号无法证明没有凭证或完全由人创作。

## 验收记录 · 2026-12-16

AICheck 0.2.0，本机二进制 SHA-256 为 `ae5b5ad6a8799b31110bbeff51f56558eff6593d07904270c5aca42dec837c7e`。其他构建环境可能产生不同摘要。配置 `AIC_FIXTURES` 为上述固定提交的 `tests/fixtures` 绝对路径，在本目录执行下列命令。

```powershell
../../.local-tools/ai-origin/env/Scripts/python.exe -m pip install pytest httpx
../../.local-tools/ai-origin/env/Scripts/python.exe -m pytest -q
```

| 输入 | 本次观察 |
| --- | --- |
| ai_ideogram.png | EXIF 中检出声明，签名状态未知 |
| ai_flux_max.jpeg | 当前凭证验证异常，需要进一步复核 |
| ai_gptimage.png | 仅历史素材出现声明，验证异常，不归因到成图 |
| 无元数据的测试 PNG | 未检出来源线索 |
| PDF 文件头 | 拒绝登记，返回 422 |

浏览器测试覆盖真实上传、查询、导出与原件哈希比对。跨案件查询、取结果和取消均返回 404。停用服务后主后端健康检查返回 200。以上验证用于检查检测流程和解释边界，不能推导准确率。

## 多媒体验收 · 2026-12-16

- 来源服务 12 项测试通过。主后端来源分析 3 项与证据卡 11 项测试通过。前端生产构建通过。浏览器验证三类记录、时间跳转、案件过滤、HTML 与 JSON 导出、移动端宽度和服务关闭。
- 真实 AASIST 和 Silero 使用项目清单校验过的隔离测试权重。11.256 秒样本含 5 个有效窗口，时间并集为 11.256 秒。高低分重叠区间为 4.0375–6.0563 秒和 7.2185–8.0750 秒。本次来源工具未检出生成标记。该样本只验证链路，不用于评估准确率。
- 原工作区相关主后端回归 30 项通过、5 项跳过、2 项失败。缺失的 WebM 样本从项目发布包提取后，隔离目录的原视频采样用例复测通过。视觉权重下载超时，双模型真实推理未完成。图像与视频来源工具使用真实文件，模型记录使用测试数据。没有在工作区安装或覆盖原工作台模型。


## 案件复核与律师引用

在核验前选定案件。核验后进入页面下方的「案件归档与人工复核」，选择归档本地版或联合版。两版分别保存和复核。服务端归档时重新读取原件并核对摘要。案件保存报告、结果摘要、证据卡和历次复核，原件仍按临时服务的清理周期处理，请单独保管原件。临时服务停止后，已有归档仍可在主后端复核和下载。

复核人可选原件定位、来源与时间线、分歧与缺口三种重点，填写修订理由。保存修订或驳回会使这份报告退出可引用列表。再次采纳后，从律师工作台重新选择证据并生成建议。备忘录保留卡片、判断边界、复核编号和解释摘要，引用段应保持完整。其他文书沿用原模板和 Word 内部核验附页。已下载的副本不会被远程撤回。复核人姓名由操作人填写，尚未绑定个人账号或数字签章。

[备忘录采纳引文示例](examples/accepted-origin.md) · [联合检测样例](examples/hybrid-review.html)。设置主后端环境变量 `LEXFLOW_ORIGIN_REVIEW_DISABLED=1` 后启动可暂停来源归档、复核及律师工作台对此类报告的引用。本地检测继续可用。
