# LexFlow 手机端

看到可疑的图片、视频、语音或文字，分享给它：在手机上找出是不是 AI 做的依据，说明在这件事里有什么用，再一步步办下去。断网可用。

## 模块

依赖只能从上往下，`core` 不碰安卓，能直接在电脑上测试和测评。

| 模块 | 做什么 |
| --- | --- |
| `app` | 界面和系统入口：分享、选中文字、快捷开关、屏幕取样、通知、小组件、扫码 |
| `platform` | 系统能力：加密存储、系统密钥库、端侧推理、音视频解码、对外动作、网络和流量记账；把一份内容从头到尾看一遍的 `Inspector` 也在这里 |
| `core:inspect` | 鉴别：文件标识、内容凭证验签、模型的前后处理、把依据合成结论 |
| `core:handoff` | 交给工作台：配对、端到端加密、材料包和原文件 |
| `core:matter` | 事项引擎：事件记录、下一步怎么走、期限、材料、文书、确认闸门 |
| `core:perception` | 认字：检测与识别、聊天气泡还原、长截图拼接 |
| `core:semantics` | 句向量，按意思找法条 |
| `core:language` | 话术线索、对方回话的意思、金额和日期、脱敏 |
| `core:knowledge` | 法规、案例、渠道和剧本的格式 |
| `core:model` | 各模块共用的基本类型：结论、证据卡、套路 |
| `tools:evaluate` | 在电脑上跑的测评，和手机用同一份 `core` |

法规、案例和剧本只有一份，放在 `backend/app/data/everyday`，打包时放进安装包。

## 几条规矩

- **结论不靠加权。**写明了的盖过猜的，能核对的盖过模型估计，见 `core/inspect` 的 `Judge`。没有「这是真的」这一档。
- **每张证据卡都要写「不能判断什么」。**写不出局限的依据，不放进来。
- **模型的分数不能单独推着人行动。**先办的事对真的和假的都一样合适；只有线索的时候，只会劝人再核实。
- **送检的文件不可信。**读每个长度字段都先核对范围；读不懂就写明读不懂，不影响别的依据。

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

手机装 `app-arm64-v8a-release.apk`，电脑上的模拟器装 `app-x86_64-release.apk`。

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

接上手机或模拟器后，从别的应用分享一份内容开始，把整个流程点一遍，同时量冷启动、内存和鉴别用时。手机上已有的 LexFlow 会先卸载：

```bash
./gradlew :app:assembleRelease :app:assembleDebug :app:assembleDebugAndroidTest
```

```bash
bash scripts/phone_check.sh build/phone
```

让手机和真的工作台对着走一遍：扫码、核对四位数、传原文件、复核、意见回到手机、两边都删掉。后端、网页的依赖和来源分析服务要先备好，写法见流水线里的「手机和工作台联调」：

```bash
bash scripts/desk_check.sh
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

测看画面、看写法的两个模型。先把材料备好，办法和结果见 [evaluation/inspect/README.md](../evaluation/inspect/README.md)：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate models /tmp/inspect/materials.json
```

测听写写错多少字：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate speech /tmp/speech/speech.json
```

测用大白话找法条：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate laws evaluation/laws/questions.json
```

测骗局话术提醒了多少、普通短信误报了多少。语料怎么取、结果说明什么，见 [evaluation/ploys/README.md](../evaluation/ploys/README.md)：

```bash
android/tools/evaluate/build/install/evaluate/bin/evaluate ploys /tmp/ploys.tsv
```

## 约定

- 警告按错误处理，不留「以后再改」。
- 对外的动作（发送、拨号、共享、上传）只能经过 `ConfirmationGate`，界面拿不到绕过它的入口。
- 事项的状态不直接改，只追加事件；每条事件带上一条的指纹。
- 云端默认关闭，打开后每次发送前都要看过内容再确认。

## 自带的样例

`app/src/main/assets/sample/` 里的三份样例都是合成的，界面上也这样写明：

- `picture.jpg`：公开数据集 GenBuster-Bench（MIT）里一段 AI 视频的一帧，由我们按 GB 45438—2025 附录 E 写入隐式标识。
- `voice.wav`：用 eSpeak NG 合成的普通话。
- `words.txt`：自己编写的一条催转账消息。
