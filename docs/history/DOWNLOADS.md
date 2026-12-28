# LexFlow 原版下载

本仓库的 `main` 分支持续更新成熟版 LexFlow 源码，包含法务／律师双入口。大型模型和演示视频音频通过 GitHub Release 分发，不进入 Git 历史。

- [最新源码 ZIP](https://github.com/qwertyuiop315/LexFlow-original/archive/refs/heads/main.zip)
- [2026-10-23 历史发布页](https://github.com/qwertyuiop315/LexFlow-original/releases/tag/v2026.10.23)
- [历史源码包（2026-10-23）](https://github.com/qwertyuiop315/LexFlow-original/releases/download/v2026.10.23/LexFlow-original-source-20261023.zip)
- [CPU 模型及演示素材包](https://github.com/qwertyuiop315/LexFlow-original/releases/download/v2026.10.23/LexFlow-original-models-media-20261023.zip)

阅读最新代码请选「最新源码 ZIP」。恢复检测功能时，把资源包内 `LexFlow-workbench/` 的内容按相对路径复制进解压后的 `LexFlow-original-main/`，避免多套一层目录。然后按 [Windows 安装说明](../local-windows.md) 安装依赖。

包内没有真实 .env、账号密钥、本地案件数据库和上传材料，保留了空密钥示例配置。外部法律大模型需要自行配置 API Key；预置模板与真实 CPU 检测模型是独立能力。此处没有加入见微方案或旧部署工程，也未额外授予第三方模型和素材的许可，原有来源与许可文件随包保留。

校验文件与两份 ZIP 一同放在 Release。SOURCE-PACKAGE-MANIFEST.json 对应原始源码 ZIP；本下载说明及公开校验摘要为仓库附加文件。
