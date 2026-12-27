# LexFlow

别人在聊天里答应你的事，帮你记到兑现为止。

![一笔押金从答应到催办的完整经过](docs/images/journey.png)

（界面由真实代码渲染，聊天是编造的示例。）

LexFlow 是一款安卓应用。在聊天里分享一张截图，手机认出谁答应了什么、多少钱、哪天之前，你核对后点一下就记下。到了日子问一声「兑现了吗」。没兑现，就告诉你下一步怎么办、还缺什么材料、话怎么说，陪你办到了结。

- **全程在手机上。**认字、找承诺、比办法、写文书都在本机完成，断网能用，不用注册。
- **对方一回复，后面跟着变。**推荐的办法、期限和证据缺口一起重算，并写明哪里变了、为什么。
- **法条只引官网原文。**22 部法规、111 条，每条带施行日期、抓取日期和网页指纹；库里查不到的条文，不让发出去。
- **没确认，发不出去。**发消息、打电话、共享、联网都要凭证，凭证只在用户确认后产生。
- **能请人帮忙。**手机扫电脑上的二维码，名字和号码先换成代号，再端到端加密送过去，服务器只经手密文。

## 仓库里有什么

| 目录 | 内容 |
| --- | --- |
| [`android/`](android/README.md) | 手机端，作品的主体：七个不依赖安卓的核心模块、平台层、界面、测评工具 |
| `backend/` | 服务端：转交密文、下发法规库、润色脱敏后的文字；同时是工作台的后端 |
| `backend/app/data/everyday/` | 法规库、办理渠道和六份办事剧本，手机端打包时直接取用 |
| `frontend/` | 网页：`/handoff` 是帮手接手的页面，其余是工作台 |
| `services/ai-origin/` | 工作台「来源分析」页用的独立服务，LexFlow 不用它 |
| `contracts/` | 手机和网页共用的对照数据：移交加解密、脱敏 |
| `evaluation/` | 测评：合成聊天截图的脚本、法条检索题、对话标注约定 |
| `docs/` | 工作台说明、部署 |

[工作台 LexFlow](docs/workbench.md) 是团队原有的案件工作台，LexFlow 的服务端和接手页面建立在它上面。手机端、法规库和剧本、跨设备移交、测评工具是这次新写的。

## 跑起来

**手机端。**需要 JDK 21 和 Android SDK 36，步骤见 [android/README.md](android/README.md)。支持安卓 8.0 及以上，不需要服务器。

**服务端。**只有移交、更新法规库和云端润色才用得到：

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

要交匿名评审的源代码，用下面这条打包。它只装已经提交的文件，去掉提交历史和指向仓库账号的链接；包里还能认出作者就停下：

```bash
python scripts/pack-anonymous-source.py LexFlow-源代码.zip --forbid 队员姓名 --forbid 学校名
```

## 现状和边界

- 剧本和文书**还没有请法律专业人士审定**。应用给的是办事参考，不是法律意见；事情复杂或金额大，请打 12348 或找律师。
- 识别只在合成的聊天截图上测过。在真实聊天上测过之前，不报准确率。
- LexFlow 用到的模型都是开源成品，只做推理，没有训练或微调。
- 服务端没有用户账号，靠一个部署级口令保护，适合自己或小范围使用。

第三方模型、字体、程序库和素材的来源与许可见 [THIRD-PARTY-NOTICE.md](THIRD-PARTY-NOTICE.md)。
