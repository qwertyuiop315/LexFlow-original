# LexFlow 手机端

把聊天里别人答应你的事记下来：到期提醒，没兑现就陪你一步步办到底。识别、理解、规划都在手机上完成，断网可用。

## 模块

依赖只能从上往下，`core` 不碰安卓，能直接在电脑上测试和测评。

| 模块 | 做什么 |
| --- | --- |
| `app` | 界面和系统入口：分享、截图、通知、小组件、快捷开关、扫码 |
| `platform` | 系统能力：加密存储、系统密钥库、端侧推理、对外动作、网络和流量记账 |
| `core:handoff` | 换到电脑上继续办：配对、端到端加密、案件包 |
| `core:matter` | 事项引擎：事件记录、下一步怎么走、期限、材料、文书、确认闸门 |
| `core:perception` | 截图变成对话：文字检测与识别、气泡还原、长截图拼接 |
| `core:semantics` | 句向量和按例句归类 |
| `core:language` | 从对话里找出答应的事：金额、日期、话语作用；脱敏 |
| `core:knowledge` | 法规、渠道和办事剧本的格式 |
| `core:model` | 各模块共用的基本类型 |
| `tools:evaluate` | 在电脑上跑的测评，和手机用同一份 `core` |

法规和剧本只有一份，放在 `backend/app/data/everyday`，打包时放进安装包。

## 构建

需要 JDK 21、Android SDK 36、Python 3。文字识别权重不进仓库，先在仓库根目录下取一次。只用包里的三个模型文件，不运行它，所以不挑 Python 版本：

```bash
pip install --no-deps --ignore-requires-python rapidocr-onnxruntime==1.4.4
```

```bash
python backend/scripts/install_ocr_models.py
```

在 `android/` 下打包，安装包在 `app/build/outputs/apk/release/`：

```bash
./gradlew :app:assembleRelease
```

打包时逐个核对模型指纹，对不上就停下。没有配置正式签名时用调试签名；正式签名从环境变量读：`POCKET_KEYSTORE`、`POCKET_KEYSTORE_PASSWORD`、`POCKET_KEY_ALIAS`、`POCKET_KEY_PASSWORD`。

## 测试

全部单元测试和界面测试，不需要手机。界面截图存到 `app/build/shots`：

```bash
./gradlew test -x testReleaseUnitTest
```

静态检查，任何警告都算错误：

```bash
./gradlew :app:lintRelease
```

接上手机或模拟器后，从别的应用分享截图开始，把整个流程点一遍，同时量冷启动、内存和识别用时。手机上已有的 LexFlow 会先卸载：

```bash
./gradlew :app:assembleRelease :app:assembleDebug :app:assembleDebugAndroidTest
```

```bash
bash scripts/phone_check.sh build/phone
```

测评和应用用同一份 `core`。先编译一次测评工具：

```bash
./gradlew :tools:evaluate:installDist
```

下面都在仓库根目录下执行。聊天截图用 Node.js 和浏览器画出来，第一次要装依赖：

```bash
npm install --prefix /tmp/shots playwright @fontsource/noto-sans-sc
```

```bash
npx --prefix /tmp/shots playwright install chromium
```

生成一批合成的聊天截图，种子不同，截图就不同。`--private 1` 会混入编造的号码和地址，用来测打码：

```bash
node evaluation/screens/render.mjs --fonts /tmp/shots --out /tmp/screens --count 60 --seed 4096 --private 1
```

测文字识别和版面还原：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate screens /tmp/screens
```

测截图打码后号码还读不读得出来：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate privacy /tmp/screens
```

测用大白话找法条：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate laws evaluation/laws/questions.json
```

## 约定

- 警告按错误处理，不留「以后再改」。
- 对外的动作（发送、拨号、共享、上传）只能经过 `ConfirmationGate`，界面拿不到绕过它的入口。
- 事项的状态不直接改，只追加事件；每条事件带上一条的指纹。
- 云端默认关闭，打开后每次发送前都要看过内容再确认。
