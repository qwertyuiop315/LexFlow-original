# Windows 本地复现与真实模型

已在 Windows、Python 3.12.15、Node.js 24 的当前电脑上完成本地复现。无需模型 API Key，检测和 OCR 均采用本地 ONNX Runtime CPU 推理。

## 打开与停止

双击根目录 **启动本地工作台.cmd**，默认进入新版工作台首页：

- AI 图像 / 视频抽帧检测：http://127.0.0.1:8784/aigc
- 音频仿声 / 语音合成检测：http://127.0.0.1:8784/audio
- 图片与扫描 PDF 文字识别：http://127.0.0.1:8784/ocr
- 案件工作台：http://127.0.0.1:8784/
- 后端文档：http://127.0.0.1:8785/docs

双击 **停止本地工作台.cmd** 可停止本项目管理的服务。数据库、上传件和日志保存在 `.local-vision/`；检测原件、结果和复核历史保存在 `.local-vision/uploads/forensics/<记录编号>/`。停止、刷新页面与重启不会清除已完成记录。启动脚本默认只绑定本机回环地址，要让手机扫码接入，见 README 的“让手机连得上”；发现端口冲突时会报错，不会停止其他程序。

当前机器的环境已经安装。如在新电脑重新安装，先准备 Python 3.11 或以上，以及 Node.js 22 或以上，然后运行：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/setup-local-windows.ps1
```

安装脚本在项目目录内安装 Python 3.12、后端虚拟环境、前端依赖及生产构建。运行中的本项目服务会先停止，安装后可再双击启动。默认前端端口 8784、后端端口 8785；前端构建固定代理到 8785。

发布包已附带经过校验的运行模型，不需要 Git 或 Git LFS。直接克隆仓库但缺少权重时才需要 Git LFS 拉取。安装过程需要联网；源码与模型包不是免安装离线程序。录屏流程见 [RECORDING-GUIDE.md](RECORDING-GUIDE.md)，本轮验收见 [LOCAL-ACCEPTANCE.md](LOCAL-ACCEPTANCE.md)。

## 真实模型

| 模型 | 能力 | 本地文件 |
| --- | --- | --- |
| [Ateeqq / SigLIP AI-Human](https://huggingface.co/Ateeqq/ai-vs-human-image-detector) | 通用生成图像初筛；视频按原件均匀抽帧后汇总 | `backend/models/aigc/siglip/model.onnx`，343,361,413 字节 |
| [Community Forensics](https://huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT) | 第二个生成图像检测模型，可对同一原件交叉检查 | `backend/models/aigc/community/model.onnx`，87,395,610 字节 |
| [Deep Fake Detector v2](https://huggingface.co/onnx-community/Deep-Fake-Detector-v2-Model-ONNX) | 人脸图像深伪初筛 | `backend/models/aigc/model_uint8.onnx`，87,333,629 字节 |
| [AASIST](https://github.com/clovaai/aasist) | 语音合成与转换线索初筛；16 kHz 单声道、重叠分段推理 | `backend/models/audio/aasist.onnx`，1,501,485 字节 |
| [Silero VAD](https://github.com/snakers4/silero-vad) | 筛选语音片段，排除非语音窗口 | `backend/models/audio/silero_vad.onnx` |
| [PP-OCRv4 / RapidOCR](https://github.com/RapidAI/RapidOCR) | 中文、英文、数字的文字检测、方向分类与识别 | `backend/models/ocr/`，三个 ONNX 权重，共约 16.2 MB |

视觉检测模型原本已由仓库通过 Git LFS 保存，本次完成下载、运行与完整性验证，并启用 Community Forensics。OCR 来源固定为 `rapidocr-onnxruntime==1.4.4` 的发行包。AASIST 使用官方预训练权重导出 ONNX，固定上游提交与标签顺序，四组输入的最大 logit 差约为 0.0000029；这项检查验证转换一致性，不表示检测精度。新增权重、原始 AASIST 权重、许可与说明随项目保存。

运行阶段不下载远程代码，不把待检媒体发送到外部模型。版本、SHA-256 与来源保存在各模型目录的 manifest.json；模型加载时校验，启动脚本还会校验 12 个模型 / 配置文件，缺失或损坏则拒绝启动。

原有 YOLOX-Nano、YuNet 与 Norfair 视频目标定位功能保留，与合成内容判断分开。

## 后端检测与案件闭环

图像、视频和音频均将原件提交给 FastAPI。后端先保存原件和运行状态，再自行解码、执行真实 ONNX 推理、保存结果与 SHA-256；前端呈现后端记录。处理失败也保留原件和失败原因，服务重启后未完成记录标记为失败，不补造结论。本机一次处理一个原件，忙碌时返回可重试提示。

每条检测记录支持：

- 恢复历史结果、下载保留原件、追加人工复核意见。
- 导出 PDF、HTML、TXT、JSON。PDF 包含检测范围、逐段 / 逐帧分数、排除原因、模型版本、原件与结果哈希及复核历史。
- 导出 ZIP，包含原件、各格式报告、JSON、已检测帧及人脸裁剪、文件校验清单。哈希用于文件完整性检查，不是电子签名或司法认证。
- 归档到现有案件。后端读取已保存结果与模型信息，创建“待复核”证据；同一结果重复归档到同一案件返回已有记录。归档不自动确认真实性。

后端接口统一位于 `/vision/forensics`，可在本机后端文档中查看：

| 接口 | 用途 |
| --- | --- |
| `GET /audio/status` | 音频模型状态与时长限制 |
| `POST /runs` | 上传原件，指定 audio / image / video、模型与采样数 |
| `GET /runs`、`GET /runs/{id}` | 历史列表与完整记录 |
| `GET /runs/{id}/original` | 下载保留原件 |
| `GET /runs/{id}/report?format=pdf` | 报告导出；支持 pdf / html / txt / json / zip |
| `POST /runs/{id}/reviews` | 追加人工复核意见 |
| `POST /runs/{id}/archive` | 从服务端结果归档案件证据 |

备份本地工作时应一起保留 `.local-vision/lexflow.db` 和 `.local-vision/uploads/`，仅备份数据库不能恢复检测原件。

## 图像、视频与音频使用

图像 / 视频页选择通用 SigLIP、Community Forensics 或人脸深伪模型，视频选择 6 / 12 / 24 帧。人脸模式先用 YuNet 定位至少 48 像素的人脸，再裁剪推理；没有适用人脸的采样明确排除，无适用采样则不生成真假结论。每个时间点取各人脸最高分，裁剪与分数均保留在记录中。

音频页接受 WAV、FLAC、MP3、M4A、OGG、WebM、MP4；后两类取第一个音轨。单文件最大 50 MB，时长 1 秒至 5 分钟，超长文件拒绝处理，不静默截断。后端 FFmpeg 解码为 16 kHz PCM，Silero 检查语音，AASIST 按约 4 秒窗口、半窗口重叠推理，最后一个窗口覆盖尾部。短录音按官方方法重复补齐，并在报告注明。静音、语音不足或严重削波片段排除；有效覆盖不足时保留“不足以检测”的结论。

音频结果可点击分段跳转播放原件。选择历史记录会从后端恢复原件与结果，也可重新检测原件并生成一条新记录。视觉检测仍只分析画面；如需核验同一视频的声音，可将原件提交到音频页。

## 界面与导航

导航在页面顶部：工作台、案件、接手、核验、文书、地图直接进入，“证据工具”和“研究资料”点开是分组菜单，其余工具在右侧“…”里；窄屏收进左上角菜单。所有原有入口保留，也可用 `Ctrl K`（Mac 为 `⌘ K`）检索功能与案件。输入 OCR 会优先匹配识别工具。

颜色只表示状态：蓝色是已完成或已确认，黄色是待处理，珊瑚红是失败、过期或高风险，灰色是未开始。圆点表示正常进展，菱形表示要处理。有先后步骤的页面，底部有一条轨道显示各步状态，点击即可切换。

案件工作区按办理步骤展开：左侧色块是这一步的清单和主要操作，右侧卡片是当前这一条。证据链、时间线、风险、清单、分析过程和修改记录收在页面下方的“案件资料与记录”。

外观在右上角“…”菜单里切换，可选“明亮”和“纸色”。选择立即生效，刷新会恢复偏好；切换颜色不改变页面布局，不清空已编辑的 OCR 文字或检测结果。

标题用 Times New Roman（没有时用随附的 Tinos）和思源宋体，正文用 Geist 和思源黑体，字体随前端打包，不请求外部字体服务。共享样式在 `frontend/app/styles/`：`tokens.css` 是颜色与字号，`base.css` 是基础元素，`ui.css` 是按钮、卡片等部件，`shell.css` 是导航与底部轨道；各页面自己的样式放在页面或组件旁边。

检测页默认展示文件与结果，样本库为独立标签，首次打开时才加载素材列表。选中样本会回到单项分析。“复核记录”读取服务端保存的原件检测记录，旧版浏览器记录仅在存在历史数据时显示。批量任务、模型说明、外部引擎对照与案件归档保留。

本轮完成生产构建和类型检查，并通过浏览器验证真实 OCR、6 帧检测、主题保存与状态保留、样本切换、搜索直达、移动导航焦点与关闭行为。首页在 320、390、1024、1440 像素宽度下没有横向溢出。界面截图保存在上级 `validation/` 的 `home-refined.png`、`home-classic.png`、`home-mobile.png`、`ocr-refined.png` 与 `aigc-refined.png`。

## OCR 使用

1. 在“图片与扫描件识别”上传 JPEG、PNG、WebP 或 PDF，点击“开始文字识别”。
2. 图片呈现文字框和逐行分数；PDF 保留页码，只有无文本层的页面执行 OCR，其他页保留原生文字。
3. 在全文框中核对、修改文字，可导出核对后的 TXT 或带原始结果、页码、文字框、模型哈希和原件哈希的 JSON。
4. 在案件中直接上传图片或扫描 PDF，也会自动识别并保存为案件材料，递增材料版本，生成待复核的脱敏记录。OCR 材料显示“请核对文字”，仍需人工完成原有确认流程。

单个文件上限 20 MB，图片上限 4800 万像素，含扫描页的 PDF 上限 50 页。长文件应拆分上传。页面取消会停止等待结果，已开始的本机处理可能继续到当前任务结束。

## 本次修复

- 模型配置显式使用 UTF-8，解决 Windows 中文默认编码下的加载错误。
- YuNet 从经过校验的内存权重加载，解决 OpenCV 无法读取包含中文用户名的 Windows 路径问题。
- 仓库缺失的 Illuminarty 连接器不再阻止整个后端启动；外部接口明确返回未安装，界面禁用未配置的外部引擎，不生成模拟检测结果。
- 补齐原仓库缺失的首页与法律文书组件，使用真实案件列表，并链接到现有文书生成、审阅和导出流程。
- Windows 本地构建不使用需要符号链接权限的 standalone 打包；其他部署构建保持原设置。
- 扩展案件材料的图片 MIME、文件头和大小校验；DOCX 解析同时提取表格内文字。
- 增加 Windows 安装、启动和停止脚本，迁移使用实际 Alembic head `0017_evidence_artifacts`。

## 验证

- 前端生产构建及 TypeScript 检查通过。
- 相关后端检查 **70 passed、1 skipped**，覆盖真实推理、原件保存、追加复核、PDF / ZIP、人脸定位缩放与坐标映射、归档去重、并发归档、损坏记录拒绝处理及重启中断恢复。跳过项依赖原仓库未提供的历史冻结评测记录，没有补造历史成绩。
- 浏览器实际完成中文图片 / 扫描 PDF 上传、识别、JSON 导出，验证桌面与手机布局。
- 中文示例的日期、8000 元工资及 1200 元加班费正确提取；单页浏览器记录约 1.5–1.7 秒，仅表示这些清晰样本的运行时间。
- 实际完成 Veo 3.1 原件 6 帧分析和 HiDF 图片深伪分析，并下载报告 / JSON。
- 新增实际音频检查：一个 LibriSpeech 人类朗读样本得到低分；四个 ASVspoof 合成样本中三个得到高分、一个处于不确定区间。结果在上级 `validation/forensics-live-validation.json`。这是少量公开样本的功能检查，不是独立精度评测。
- SigLIP 和 Community Forensics 对同一 Veo 3.1 视频实际解码与推理，混合高低分时保留不确定结论。
- 音频页面实际完成播放、后端复核保存、PDF 下载、刷新恢复与主题切换后保留结果。报告示例在上级 `validation/音频检测报告示例.pdf`。
- 音频页在 320、390、1024、1440 像素宽度下无横向溢出；延迟返回的历史原件不会替换后来选中的录音。新增页面截图在上级 `validation/audio-workbench.png`、`audio-mobile.png` 和 `aigc-server-workbench.png`。
- 实际案件中验证材料保存、版本递增与待复核脱敏记录。
- Windows 安装、停止、重启、重复启动经过本机验证；首页、检测页、OCR 页、目标定位页、文书页及后端健康接口均返回 200。

重跑后端检查：

```powershell
cd backend
$env:PYTHONUTF8 = '1'
.venv/Scripts/python.exe -m pytest tests/test_local_forensics.py tests/test_local_ocr.py tests/test_aigc_inference_contract.py tests/test_local_vision_windows.py tests/test_storage.py tests/test_health.py tests/test_workspace_access.py -q
```

## 网络实例测试（2026-10-12）

从互联网新下载 24 个原始文件，执行 38 次矩阵推理：8 张检测图片、5 个视频、8 段音频和 3 张 OCR 图片。来源包括 scikit-image / NASA 真实照片、Stable Diffusion 官方生成示例、HiDF 换脸样本、CogVideoX 生成视频、STALL 的 MSR-VTT 真实对照、F5-TTS 中英文合成语音、LibriSpeech 真人朗读，以及 RapidOCR / PaddleOCR 的文字图片。

下载与后端调用全部成功；35 条媒体记录验证了保留原件，3 套 PDF / ZIP 导出通过校验。另用浏览器实际恢复、播放 F5-TTS 录音、导出 PDF，并确认 OCR 全文与后端一致。原始文件、来源依据与哈希、完整 JSON、人工文字对照和可筛选报告位于上级 `validation/internet-examples-2026-10-12/`。

检测效果没有全部通过：按模型调用计，6 次误报、2 次漏检、12 次不确定。SigLIP 对 NASA 照片及两个真实视频误报；人脸模型对四份 HiDF 样本返回三个不确定、一个低分漏检；Community 漏检一个 CogVideoX 视频。AASIST 对三段 LibriSpeech 真人录音均误报，五段 F5-TTS 合成语音均因片段高低分冲突而待定。三段真人朗读来自同一说话者与章节，未覆盖中文真人对照。

OCR 在两张中文图片中分别命中 9/11 和 17/18 个人工预先选定的关键文字，存在装饰文字漏识别和“鳞层”误成“磷层”。低分辨率、不均匀照明的英文扫描页漏行明显；整图人工转录、忽略空白和大小写的字符错误率为 47.04%。关键文字命中不能等同于文档准确率。

这批便利样本只用于实例与失败案例检查，训练集重叠未知，多个模型运行同一文件不构成独立样本；没有按结果修改阈值或删除失败案例。接口可用与检测可靠是两项不同的验收结论。当前应优先改进音频跨域表现，再完善视觉模型独立验证与 OCR 漏行处理。

仓库根目录重跑：

```powershell
& backend\.venv\Scripts\python.exe scripts\test-internet-examples.py --output ..\validation\internet-examples-2026-10-12 --rerun
```

测试脚本默认恢复哈希一致的下载文件和已成功结果；`--rerun` 强制重新调用后端，`--fetch-only` 仅下载样本。每次结果保存模型版本与哈希，方便后续更换模型后对照。

## 当前边界

模型输出是未经业务校准的初筛分数，不表示“AI 含量”，也不能独立证明内容真假。视频画面使用抽帧图像分类，尚无专门时序检测；声音需通过音频页另行检查。AASIST 训练域为 ASVspoof 2019 Logical Access，中文、电话转码和当前仿声生成器尚无独立业务验证；人脸模型不识别身份。OCR 的手写、模糊、竖排、复杂表格仍需人工核对。本次未训练或微调模型，未建立独立生产精度评测集，不能称为已经完成司法鉴定认证的系统。

法律事实提取、法律分析和外部法规 / 类案检索仍遵循原项目配置。本地启动允许清楚标记的备用解析及示例研究数据；真实法律 LLM 和外部检索需另行配置服务端凭据，本次不把这些模块称为真实在线服务。

检测媒体沿用原仓库许可；STALL / HiDF 样本具有非商业限制。改动仅保存到本地，未推送 GitHub 或部署公开网站。
