# LexFlow

看到可疑的图片、视频、语音或文字，先看清是不是 AI 做的，再弄明白它在你这件事里有什么用，然后一步步办下去。

![从收到一张海报，到店家回话的完整经过](docs/images/journey.png)

（界面由真实代码渲染，人物、店铺和聊天都是虚构的。）

LexFlow 由一款安卓应用和一个网页工作台组成。普通人在手机上看清楚、弄明白、办下去；复杂的事交给电脑上的工作台做深度复核，由律师写出意见，再回到手机上。

- **依据分级，不给一个孤零零的百分比。**文件里的国家标准标识、内容凭证的签名、画面上写明的字能当场核对；模型估计只当线索。每张证据卡写三句话：看到了什么，能支持什么，不能判断什么。结论里没有「这是真的」。
- **鉴别之后接着办。**选一下这件事和你有什么关系，同一个结果在不同处境里意思不同：法律上要说明哪几件事，它填上了哪一块，还缺什么，现在先做哪一步。
- **先做不会错的事。**像骗局的话，不管是不是 AI，先提醒停手；模型给的分只当线索，单凭它，最多劝人再去核实。
- **全程在手机上。**鉴别、查法条、写文书都在本机完成，断网能用，不用注册。
- **没确认，发不出去。**发消息、打电话、共享文件、交给工作台都要凭证，凭证只在用户确认后产生。更新法规库只下载，不带走任何内容。
- **法条只引官网原文。**29 部法规、138 条，每条带施行日期、抓取日期和网页指纹；库里查不到的条文，不让发出去。

## 仓库里有什么

| 目录 | 内容 |
| --- | --- |
| [`android/`](android/README.md) | 手机端：八个不依赖安卓的核心模块、平台层、界面、测评工具 |
| `frontend/` | 网页工作台：深度鉴别、证据卡采纳、案件工作区；`/handoff` 接收手机交来的事 |
| `backend/` | 服务端：工作台的后端、重模型鉴别、移交中转（只存密文）、知识包下发 |
| `backend/app/data/everyday/` | 知识包：法规、案例、办理渠道和八份剧本，手机端打包时直接取用 |
| `services/ai-origin/` | 文字和代码来源分析服务；手机端用的中文写作风格权重也在这里 |
| `contracts/` | 手机和网页共用的对照数据：移交加解密、脱敏 |
| `evaluation/` | 测评：鉴别、标识与凭证、骗局话术、文字识别、法条检索 |
| `docs/` | 工作台说明、部署 |

[网页工作台](docs/workbench.md)是团队原有的；手机端、知识包、跨设备移交和测评工具是这次新写的。

## 跑起来

**手机端。**需要 JDK 21 和 Android SDK 36，步骤见 [android/README.md](android/README.md)。支持安卓 8.0 及以上，不需要服务器。

**服务端。**工作台、移交、更新知识包和云端润色才用得到：

```bash
cd backend
uv sync --frozen --python 3.12
uv run alembic -c alembic.ini upgrade head
uv run uvicorn app.main:app --port 8000
```

**网页。**另开一个终端，然后打开 <http://localhost:3000>：

```bash
cd frontend
corepack enable
pnpm install --frozen-lockfile
pnpm dev
```

模型密钥、存储、数据库升级等配置见[工作台说明](docs/workbench.md)。

## 检查和测试

每次推送后自动跑一遍，见 [.github/workflows/ci.yml](.github/workflows/ci.yml)。在自己电脑上跑：

| 查什么 | 在哪个目录 | 命令 |
| --- | --- | --- |
| 后端 | `backend/` | `uv run ruff check . && uv run pytest -q -n auto` |
| 法规库和剧本 | `backend/` | `uv run python scripts/everyday/validate.py` |
| 网页 | `frontend/` | `pnpm lint && pnpm test && pnpm build` |
| 手机端 | `android/` | `./gradlew :app:lintRelease test -x testReleaseUnitTest` |
| 手机或模拟器上走完整流程 | `android/` | `bash scripts/phone_check.sh build/phone` |
| 手机和工作台对着走一遍 | `android/` | `bash scripts/desk_check.sh` |

要交匿名评审的源代码，用下面这条打包。它只装已经提交的文件，去掉提交历史和指向仓库账号的链接；包里还能认出作者就停下：

```bash
python scripts/pack-anonymous-source.py LexFlow-源代码.zip --forbid 队员姓名 --forbid 学校名
```

## 现状和边界

- 鉴别结论是线索和依据，**不是司法鉴定**。对新的生成工具，模型会漏；没看出痕迹不等于是真的。测过什么、效果怎样，见 [`evaluation/inspect`](evaluation/inspect)。
- 剧本和文书**还没有请法律专业人士审定**。应用给的是办事参考，不是法律意见；事情复杂或金额大，请打 12348 或找律师。
- 看画面的模型用的是开源权重，没有训练或微调；中文写作风格模型是团队用公开数据训练的逻辑回归。
- 服务端没有用户账号，靠一个部署级口令保护，适合自己或小范围使用。

第三方模型、字体、程序库和素材的来源与许可见 [THIRD-PARTY-NOTICE.md](THIRD-PARTY-NOTICE.md)。
