# 骗局提醒认不认得出

`PloyReader` 从一段话里找十类套路，再决定要不要提醒。提醒分两档：

- **先停手**（红）：要钱或要密码，再加上别的一类；要验证码、支付密码的话，或者提到「安全账户」，单独一句就算；自称公检法，又引你加微信、下载软件，或者不让你告诉别人、不让挂电话，也算。
- **先核实**（黄）：还够不上先停手，但有自称的身份、催促、要保密这类线索凑在一起。

两档都不看是不是 AI 做的。

## 用什么测

公开的 [Telecom_Fraud_Texts](https://github.com/ChangMianRen/telecom_fraud_texts_5)，提交 `9526a1ee14a800045ee349156f667b6b9cfd9921`，GPL-3.0，作者写明只供高校和科研机构做研究，不得商用，使用时注明出处：

> Li, J.; Zhang, C.; Jiang, L. Innovative Telecom Fraud Detection: A New Dataset and an Advanced Model with RoBERTa and Dual Loss Functions. Appl. Sci. 2024, 14, 11628. https://doi.org/10.3390/app142411628

原文不放进这个仓库，也不进安装包。去掉重复以后有 11570 条，按内容的哈希分成两半：改规则时只看 `rules` 那一半的例子，下面的数都来自 `held` 那一半。

## 结果

| 话 | 条数 | 原来的规则拦住 | 现在先停手 | 现在先核实 | 有提醒（95% 区间） |
| --- | --- | --- | --- | --- | --- |
| 冒充公检法 | 499 | 36.5% | 71.7% | 12.6% | 84.4%（80.9～87.3） |
| 贷款诈骗 | 524 | 55.9% | 67.2% | 19.5% | 86.6%（83.5～89.3） |
| 冒充客服 | 522 | 41.0% | 54.0% | 32.0% | 86.0%（82.8～88.7） |
| 冒充领导、熟人 | 483 | 26.9% | 37.9% | 33.3% | 71.2%（67.0～75.1） |
| **四类合计** | 2028 | 40.4% | 57.9% | 24.3% | **82.2%**（80.5～83.9） |
| 普通短信（不该提醒的） | 3859 | 0.3% | 1.1% | 1.2% | **2.3%**（1.9～2.9） |

提醒多了一倍，代价是普通短信的误报从 0.3% 到 2.3%，其中一半只是黄色的「先核实」。每一类套路命中多少次在 `results.json` 里。

## 说明不了什么

- **不是真实聊天。**诈骗的文本多是整段的通话独白，写法很整齐，有些像是改写出来的；普通短信多是广告和问候。真实聊天里一句一句地说，漏的会更多，误报多少也不知道。
- **漏掉的不到五分之一。**有的条目本身看不出可疑的动作，如介绍课程、订餐、打听航班；冒充领导、熟人的漏得最多，因为借钱、托人办事的话和真的亲友说得一样，规则只看到一种套路就不提醒。
- `held` 那一半的合计数在定稿前看过几次，最后几处修改是单元测试发现的问题（「安全账户」「把钱存进」「反诈中心」），不是照着它的例子改的。
- 语料是 2024 年公开的，新的说法不在里面。

所以界面只说「像」，没有提醒的时候也不说「安全」。

## 重跑

在仓库根目录：

```bash
git clone https://github.com/ChangMianRen/telecom_fraud_texts_5 /tmp/telecom_fraud
python3 -I evaluation/ploys/prepare.py /tmp/telecom_fraud /tmp/ploys.tsv
(cd android && ./gradlew :tools:evaluate:installDist)
android/tools/evaluate/build/install/evaluate/bin/evaluate ploys /tmp/ploys.tsv --report evaluation/ploys/results.json
```
