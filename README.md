# LexFlow

LexFlow 把手机端的材料初筛与电脑端的案件复核连在一起。用户可以在 Android 上检查可疑内容，确认后将材料交给工作台。律师可以核对原件、比较软件作品、检索法源，再根据已确认的证据起草文书。

![从收到可疑海报到与商家沟通的示例流程](docs/images/journey.png)

图中人物、店铺和聊天内容均为虚构。

## 从哪里开始

| 需要做的事 | 入口与说明 |
| --- | --- |
| 在手机上初筛图片、视频、语音和文字，查看风险提示并移交材料 | [Android 应用](android/README.md) · [手机与工作台交接](docs/workbench.md#接手一件事) |
| 识别扫描件、复核媒体检测依据，保留原件和证据卡 | [本地模型](docs/local-vision.md) · [证据与复核](docs/evidence-and-software.md) · [内容来源分析](services/ai-origin/README.md) |
| 比较 GitHub 快照、压缩包和源码，追踪片段在不同版本的变化 | [软件分析与复验](docs/software-analysis.md) |
| 管理私人资料和团队权限，勾选历史材料，检索长卷，使用提示词与 Word 模板出稿 | [律师工作空间](docs/lawyer-guide.md) · [案件流程](docs/workbench.md) |
| 管理跨案件授权、数据脱敏和撤回，运行独立评测或离线偏好训练 | [学习与法律任务评测](docs/learning-evaluation.md) |

## 启动工作台

**已有数据的用户**请先停机并[备份数据库和附件](docs/workspace-backup.md)，保留原密钥，在副本上按[升级说明](docs/deployment.md#数据库升级和回滚)验证迁移后再切换。当前数据库版本为 `0030_case_ids`。

**Windows 本机使用**请按 [Windows 安装说明](docs/local-windows.md) 准备环境和模型资源，再双击根目录的 `启动本地工作台.cmd`。退出时使用 `停止本地工作台.cmd`。源码包不含完整的模型权重和演示媒体。

**开发环境**需要 Python 3.12、uv、Node.js 和 pnpm。新建本地开发库时，在仓库根目录打开两个终端，分别启动后端和前端。请先确认 `DATABASE_URL` 没有指向正式数据库。

```sh
cd backend
uv sync --frozen --python 3.12 --group software
uv run --frozen --group software alembic upgrade head
uv run --frozen --group software uvicorn app.main:app --port 8000
```

```sh
cd frontend
pnpm install --frozen-lockfile
pnpm dev
```

访问 [工作台](http://localhost:3000) 或 [后端接口文档](http://localhost:8000/docs)。律师工作空间在 `/counsel/studio`。模型服务、示例数据和外部检索见[工作台配置](docs/workbench.md#配置)。部署到服务器前请阅读[部署与访问控制](docs/deployment.md)。

## 开发与验证

| 目录 | 验证命令 |
| --- | --- |
| `backend/` | `uv run --frozen --group software pytest -q -n auto` |
| `frontend/` | `pnpm lint && pnpm test && pnpm build` |
| `android/` | `./gradlew :app:lintRelease test -x testReleaseUnitTest` |

[持续集成](.github/workflows/ci.yml) · [媒体初筛评测](evaluation/inspect/README.md) · [风险提示评测](evaluation/ploys/README.md) · [截图与隐私评测](evaluation/screens/README.md) · [法规资料验证](evaluation/laws/README.md)

## 数据与使用边界

- 检测分数和代码匹配只提供复核线索。请回到原件核对上下文、共同来源和授权范围。法律分析与文书需由专业人员复核。
- 勾选工作空间材料仅决定本次取材范围。跨案复用和离线训练分别需要授权与审核。启用外部模型前，请确认允许发送的内容与服务范围。
- 请将案件库、附件、备份、密钥、训练批次和评测输出保存在版本控制之外。仓库保留运行所需的资料、测试输入、来源清单和许可说明。
- 第三方模型、字体、程序库和素材各有使用条件，详见[第三方声明](THIRD-PARTY-NOTICE.md)。
