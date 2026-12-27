# 第三方组件、模型与素材

第一部分是 LexFlow 手机端用到的，第二部分是网页工作台用到的。除下面列出的以外，仓库里的代码都是自己写的。

## 一、手机端

### 随安装包发布的模型

下表都是第三方开源权重，只用来推理，没有训练或微调；后三个的许可全文随安装包发布，见 `android/platform/models/licenses/`。看中文写作风格的 `cn.json` 是团队自己用公开数据训练的逻辑回归，和网页工作台用同一份。打包时按 `android/platform/models/manifest.json` 逐个核对 SHA-256。

| 用途 | 模型 | 许可 | 从哪里取 |
| --- | --- | --- | --- |
| 找出图片里的每一行字 | PaddleOCR PP-OCRv4 检测 | Apache-2.0 | `rapidocr-onnxruntime` 1.4.4 |
| 把一行字认成文字 | PaddleOCR PP-OCRv4 识别 | Apache-2.0 | `rapidocr-onnxruntime` 1.4.4 |
| 比较两句话意思是否接近 | BAAI bge-small-zh-v1.5，ONNX 量化版 | MIT | Maven 包 `langchain4j-embeddings-bge-small-zh-v15-q`，只取模型和词表 |
| 看画面有没有 AI 图的痕迹 | Community Forensics ViT-S/16，权重改存成 INT8 | MIT | Hugging Face `buildborderless/CommunityForensics-DeepfakeDet-ViT`，转换用 `android/scripts/build_picture_model.py` |
| 找出录音里的说话声 | Silero VAD | MIT | GitHub `snakers4/silero-vad` |
| 把录音里的普通话写成字 | k2-fsa 流式 zipformer 中文 14M，权重改存成 16 位 | Apache-2.0，发布包里的 README 写明；没写用什么数据训练 | GitHub `k2-fsa/sherpa-onnx` 发布的 `sherpa-onnx-streaming-zipformer-zh-14M-2023-02-23`，转换用 `android/scripts/build_speech_model.py` |

模型之外的部分是自己写的：检测框后处理、切行、字典解码、中文分词、聊天版面还原、截图拼接、图片缩放、视频取帧、声音重采样、分句、听写的特征提取和解码、话术线索、标识解析和凭证验签。

### 字体

标题字是思源宋体（Noto Serif SC）的子集，SIL Open Font License 1.1，许可全文随安装包发布，见 `android/app/src/main/assets/licenses/`。

### 程序库

| 库 | 许可 |
| --- | --- |
| Kotlin 标准库、kotlinx.coroutines、kotlinx.serialization | Apache-2.0 |
| AndroidX：Compose、Navigation、Room、WorkManager、Glance、CameraX 等 | Apache-2.0 |
| ONNX Runtime | MIT |
| OkHttp、Okio | Apache-2.0 |
| ZXing core | Apache-2.0 |
| 只在测试时用：JUnit 4（EPL-1.0）、Robolectric（MIT）、Roborazzi（Apache-2.0）、UI Automator（Apache-2.0） | 见左 |

### 内容凭证的信任名单

`android/core/inspect/src/main/resources/c2pa/` 里是 C2PA 官方公布的签名机构和时间戳机构证书（2026-12-21 版），取自 GitHub `c2pa-org/conformance-public`，许可是 CC BY 4.0（C2PA Conformance Program），只用来判断凭证是谁签的。除文件开头加的几行说明外，内容未改。

### 自带的样例

`android/app/src/main/assets/sample/` 和测试用的海报，画面取自公开数据集 GenBuster-Bench（数据卡写明 MIT；数据集里底层素材的权利没有另行核实），文案和标识是自己加的；声音用 eSpeak NG 合成。

`android/core/inspect/src/test/resources/speech.wav` 是一句真人录音，只在测试里用，取自清华大学 CSLT 公开的 THCHS-30（Apache-2.0，经 GitHub `langtern/THCHS-30` 提交 06164d1 转存），转成了 16 kHz 单声道。

### 法规、案例和官方渠道

`backend/app/data/everyday` 里的条文和案例取自中国政府网和最高人民法院网站。条文原文一字未改；案例是概述，附原页链接。来源网址、抓取日期和网页指纹记在 `sources.json`。白话解释、办事剧本和文书是自己写的。

## 二、网页工作台

本地版加载固定 ONNX 权重。各模型目录的 manifest.json 记录来源、版本与 SHA-256；模型卡和随附 LICENSE / NOTICE 保留在发布包中。SigLIP 和 Deep Fake Detector v2 上游声明 Apache-2.0；Community Forensics、AASIST、Silero VAD 声明 MIT；OCR 与目标定位模型请查看相应目录的许可说明。

frontend/public 内含研究演示素材和来源元数据，其中部分 HiDF / STALL 素材限制为非商业研究用途。此次交付用于内部研究和本地演示，不代表所有素材已经获得商业再分发或公开宣传视频许可。公开宣传时应换成团队自行制作、取得授权的图像、录音和视频，并保留模型归属说明。

没有把本地数据库、用户上传原件、复核记录、服务日志、API 密钥或浏览器数据装入源码与模型发布包。原始训练权重和运行阶段未使用的模型变体不随包交付；发布包保留正在使用的模型及配置。

视频二创比对的新增素材来自 Blender Foundation 官方发布的 Big Buck Bunny、Sintel 预告片、Tears of Steel 预告片与 Elephants Dream 预告片。前 3 部使用 CC BY 3.0，Elephants Dream 使用 CC BY 2.5；来源网站声明、版权归属、下载与影片原件哈希，以及截取、转码、镜像、裁切、字幕、水印、调速、片段重排、重复和混剪记录保存在 `frontend/public/video-comparison-examples/`。新增片段均移除了音轨。这些编辑对照不代表实际侵权事件或实际 AI 生成，前端不向推理提交改动标签或预期结果。

界面字体随前端依赖打包，均为 SIL Open Font License 1.1：思源宋体（Noto Serif SC）、思源黑体（Noto Sans SC）、Geist、Tinos。来自 `@fontsource` 与 `@fontsource-variable` 软件包，许可全文在各软件包目录的 LICENSE 文件中。

接收移交页的二维码由 qrcode.react 生成，采用 ISC 许可；它内含 Project Nayuki 的 QR Code generator，采用 MIT 许可。版权声明在软件包的 LICENSE 和源码中。

### 软件比较、来源分析和律师建议

手机端不用这几页。解析库要另外安装（`uv sync --group software`），不随作品发布。

| 组件 | 许可 | 说明 |
| --- | --- | --- |
| tree-sitter 及十种语言的语法包、openpyxl、pefile | MIT | 解析源码、表格和程序文件 |
| psutil | BSD-3-Clause | 性能测试脚本用它量内存和处理器占用 |
| pyelftools | 公有领域 | 解析程序文件 |
| PyMuPDF | AGPL-3.0 或商业许可 | 软件比较导出 PDF 时用。要是部署时不公开源码，就别装它，或者买商业许可 |
| 80 份开源 JavaScript 文件的指纹 | 各包的许可记在 `library.json` | 用来排除公共代码；只存摘要，不含源码 |

`services/ai-origin/models/` 里的几份参数是团队用公开数据训练的逻辑回归，数据来自 NLP2CT/NLPCC-2025-Task1 和 Shinwoo-Park/LPcode，使用前请核对原仓库的许可。律师建议的步骤参考了三个公开仓库，仓库名和固定的提交号写在 `backend/app/services/counsel.py` 的 `SOURCES`，没有运行其中的脚本。
