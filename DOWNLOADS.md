# LexFlow 原版下载

本仓库保存原版 LexFlow 的源码快照，包含法务／律师双入口。大型模型和演示视频音频通过 GitHub Release 分发，不进入 Git 历史。

- [发布页](https://github.com/qwertyuiop315/LexFlow-original/releases/tag/v2026.10.23)
- [源码包：给 AI 阅读](https://github.com/qwertyuiop315/LexFlow-original/releases/download/v2026.10.23/LexFlow-original-source-20261023.zip)
- [CPU 模型及演示素材包](https://github.com/qwertyuiop315/LexFlow-original/releases/download/v2026.10.23/LexFlow-original-models-media-20261023.zip)

先读 [AI-READ-FIRST.md](AI-READ-FIRST.md)。只看代码时下载源码包即可；恢复检测功能时，将两个 ZIP 解压到同一父目录，合并为一个 `LexFlow-workbench` 文件夹，再按 LOCAL-WINDOWS.md 安装依赖。

包内没有真实 .env、账号密钥、本地案件数据库和上传材料，保留了空密钥示例配置。外部法律大模型需要自行配置 API Key；预置模板与真实 CPU 检测模型是独立能力。此处没有加入见微方案或旧部署工程，也未额外授予第三方模型和素材的许可，原有来源与许可文件随包保留。

校验文件与两份 ZIP 一同放在 Release。SOURCE-PACKAGE-MANIFEST.json 对应原始源码 ZIP；本下载说明及公开校验摘要为仓库附加文件。
