# 读聊天截图、遮号码

截图全是脚本合成的，没有真实聊天。话从 `corpus.txt` 里取，号码和地址是编的。标准答案和截图一起生成，不用人标。

## 读截图

120 张，6 种界面样式各 20 张，其中群聊 21 张、长截图 13 张、压缩成 JPEG 的 52 张。一共 1157 条消息、19825 个字。

| 看什么 | 结果 |
| --- | --- |
| 消息找到了几条 | 1156 / 1157，另外多认出 1 条不存在的 |
| 是谁说的 | 1156 / 1156 |
| 整条一字不差 | 1145 / 1156 |
| 错的字 | 16 / 19825 |
| 聊天标题 | 98 / 98 |
| 群里的昵称 | 94 / 94 |

错的多半是形近字：孳息认成擎息，遗嘱认成遗瞩。

## 遮号码和地址

60 张截图里混进 235 处编造的手机号、固定电话、身份证号、银行卡号、微信号、邮箱和地址。先认字，再换代号、涂黑，然后把涂黑的图重新认一遍，看还读不读得出来。

| 看什么 | 结果 |
| --- | --- |
| 换成代号的文字里还读得出 | 0 / 235 |
| 涂黑的截图上还读得出 | 0 / 235 |
| 345 条普通消息，文字里误遮 | 0 条 |
| 345 条普通消息，涂黑以后读不出 | 1 条 |

每一类的数字在 `results.json` 里。

## 重跑

画图要用 playwright 和思源黑体，装在哪个目录就用 `--fonts` 指过去。认字的权重按 [安卓端说明](../../android/README.md) 先装好。在仓库根目录：

```bash
node evaluation/screens/render.mjs --fonts 装了依赖的目录 --out screens-plain --count 120 --seed 2027
node evaluation/screens/render.mjs --fonts 装了依赖的目录 --out screens-private --count 60 --seed 4096 --private 1
(cd android && ./gradlew :tools:evaluate:installDist)
android/tools/evaluate/build/install/evaluate/bin/evaluate screens screens-plain
android/tools/evaluate/build/install/evaluate/bin/evaluate privacy screens-private
```

## 说明不了什么

合成的截图比真实的好认：没有表情包、引用、转账卡片和语音条，字体也只有一种。规则和测试图是同一批人做的，真实截图上会漏多少还不知道。所以发出去之前，应用总是让用户自己先看一遍要发的内容。
