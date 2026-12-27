# 模型与示例素材来源

本地版加载固定 ONNX 权重。各模型目录的 manifest.json 记录来源、版本与 SHA-256；模型卡和随附 LICENSE / NOTICE 保留在发布包中。SigLIP 和 Deep Fake Detector v2 上游声明 Apache-2.0；Community Forensics、AASIST、Silero VAD 声明 MIT；OCR 与目标定位模型请查看相应目录的许可说明。

frontend/public 内含研究演示素材和来源元数据，其中部分 HiDF / STALL 素材限制为非商业研究用途。此次交付用于内部研究和本地演示，不代表所有素材已经获得商业再分发或公开宣传视频许可。公开宣传时应换成团队自行制作、取得授权的图像、录音和视频，并保留模型归属说明。

没有把本地数据库、用户上传原件、复核记录、服务日志、API 密钥或浏览器数据装入源码与模型发布包。原始训练权重和运行阶段未使用的模型变体不随包交付；发布包保留正在使用的模型及配置。

视频二创比对的新增素材来自 Blender Foundation 官方发布的 Big Buck Bunny、Sintel 预告片、Tears of Steel 预告片与 Elephants Dream 预告片。前 3 部使用 CC BY 3.0，Elephants Dream 使用 CC BY 2.5；来源网站声明、版权归属、下载与影片原件哈希，以及截取、转码、镜像、裁切、字幕、水印、调速、片段重排、重复和混剪记录保存在 `frontend/public/video-comparison-examples/`。新增片段均移除了音轨。这些编辑对照不代表实际侵权事件或实际 AI 生成，前端不向推理提交改动标签或预期结果。

界面字体随前端依赖打包，均为 SIL Open Font License 1.1：思源宋体（Noto Serif SC）、思源黑体（Noto Sans SC）、Geist、Tinos。来自 `@fontsource` 与 `@fontsource-variable` 软件包，许可全文在各软件包目录的 LICENSE 文件中。

“接手一件事”的二维码由 qrcode.react 生成，采用 ISC 许可；它内含 Project Nayuki 的 QR Code generator，采用 MIT 许可。版权声明在软件包的 LICENSE 和源码中。
