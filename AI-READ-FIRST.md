# LexFlow 源码交接

[下载最新源码](https://github.com/qwertyuiop315/LexFlow-original/archive/refs/heads/main.zip)。模型与媒体沿用独立资源包，合并步骤见 [下载说明](DOWNLOADS.md)。以下交接包说明和校验清单对应 2026-10-23 的原始发布快照。

此包只取当前成熟 LexFlow 主项目的实际文件，包含已有未提交改动。没有混入见微系列、旧部署目录、录屏工程、依赖缓存、本地案件、上传材料或账号密钥。法务／律师双入口保留。界面版式、颜色和字体以 `frontend/app/styles/` 为准，说明见 LOCAL-WINDOWS.md 的“界面与导航”。

## 给另一个 AI

直接上传 `LexFlow-original-source-20261023.zip`。本包解压根目录为 `LexFlow-workbench/`，文件路径相对于该目录。请先读本文件、README.md、CLOUD-STATUS-20261020.md 和 SOURCE-PACKAGE-MANIFEST.json，然后读 frontend/package.json、frontend/app/layout.tsx、frontend/components/AppShell.tsx、frontend/components/WorkspaceMode.tsx、frontend/lib/api.ts、backend/app/main.py、backend/app/models.py 和 backend/app/schemas.py，再按模块继续。

重点模块：frontend/app/aigc、audio、ocr、copyright/video-verification、content-matters、corporate、lawyer；backend/app/api；backend/app/services；backend/app/skills（其中 skills/runtime 是正式源码，不是缓存）。公开法律资料在 backend/app/data 和前端案例配置中。

请以实际代码为准，不要将预置模板、模型分数或界面状态当作整体准确率或已接入外部大模型。先理解现状，后按用户需求修改。SOURCE-PACKAGE-MANIFEST.json 记录包内文件的 SHA-256，未携带 .git。

## 模型和演示视频

大型 CPU 模型、视频和音频单独放在 `LexFlow-original-models-media-20261023.zip`。RESOURCE-LOCATIONS.json 列出这些文件及来源 manifest 中已有的模型校验值。另一个 AI 阅读代码通常不需要上传资源包。

若要恢复运行，将两份 ZIP 解压到同一个父目录，合并为同一个 LexFlow-workbench 文件夹，再按 LOCAL-WINDOWS.md 安装运行依赖并启动。资源包内也不含依赖环境。这里只保留了空密钥的 backend/.env.example 模板，不含真实 .env。法律外部大模型需要自行配置合法可用的服务密钥。

本包是源码和资源交接包，不是免安装可执行程序。2026-10-20 云端验收说明是历史记录，这次打包没有更改在线服务。
