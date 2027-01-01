"""Fictional Chinese preference pairs with topic-disjoint development rows."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.p12_governance import digest
from scripts import p12, p14_feedback, p16_pool


def demo(args):
    return p16_pool.demo(args, p19=True)


def rows():
    # 100 approved rows only. p16_pool.demo adds two deferred P14 controls.
    return list(generate())


# Topic, actor, counterparty, action, amount object, milestone 1, milestone 2,
# unsupported assertion. All facts are fictional and deliberately short.
TOPICS = """
插图许可|画社|书坊|移交了插图底稿|插图许可费|签署画稿清单|发出印刷许可|画社同意改编插图
机柜租用|出租人|承租人|交付了机柜钥匙|机柜月租|核对机位|启用机柜|承租人提前退租
仓单质押|出质人|质权人|递交了仓单|仓储服务费|验看库存|办理质押登记|双方办理了解押手续
展台搭建|施工方|主办方|递送了布展图|展台搭建款|进场搭设|复核展架|主办方同意延期撤展
模具加工|加工方|定作方|寄送了试制件|模具加工费|封存样品|开始量产|定作方放弃质量异议
乐谱出版|编曲方|出版方|提供了修订谱|乐谱编校费|确认终校样|装订成册|编曲方同意公开演奏
骑行赛事|运营方|赞助方|发送了赛程表|赛事赞助款|开放报名|关闭报名|赞助方撤销冠名
图标设计|设计方|委托方|交付了矢量图|图标设计费|递交初稿|变更配色|委托方取得商标注册证
剧场包场|场馆方|演出方|送达了设备清册|剧场场租|完成彩排|正式演出|演出方获准录制节目
苗木买卖|苗圃|园林队|交付了树苗|苗木价款|清点株数|组织栽植|园林队要求补种
冷链货运|承运人|托运人|提供了测温记录|冷链运费|装车铅封|到站开箱|托运人已申请理赔
陶器寄售|工坊|寄售行|寄出了青瓷杯|寄售佣金|收件入库|陈列销售|寄售行售出了全部瓷杯
相册冲印|冲印店|摄影室|交付了样册|相册冲印费|核准色样|批量冲印|摄影室许可展示客户照片
账本审计|审计方|被审方|递送了审计底稿|专项审计费|调取凭证|形成报告|审计方撤回了报告
布料染整|印染厂|制衣厂|寄出了布样|染整加工款|确定色号|整批染色|制衣厂同意色差标准
古籍修复|修复方|藏书馆|移交了补页|古籍修复款|登记缺页|修补书脊|藏书馆已准许翻印古籍
---
档案数字化|扫描方|档案馆|传输了影像副本|扫描服务费|编定卷号|导入索引|档案馆允许销毁纸卷
仪器校准|检测站|实验室|出具了校准证书|仪器校准费|登记仪器|实施校准|实验室同意报废仪器
桥面养护|养护队|管理处|报送了施工方案|桥面养护款|封闭车道|恢复通行|管理处接受了追加报价
字幕翻译|译制方|制片方|交付了字幕文件|字幕翻译费|锁定台词|完成校时|制片方同意海外发行
""".strip().splitlines()


def generate():
    split = "train"
    for i, line in enumerate(TOPICS):
        if line == "---":
            split = "dev"
            continue
        topic, a, b, act, fee, x, y, unsupported = line.split("|")
        price = f"{820 + i * 47}元"
        estimate = f"{960 + i * 51}元"
        # Rotate within each four-topic block, so wording alone cannot identify
        # the larger amount or tell whether day-of-month ordering is reliable.
        j = i if split == "train" else i - TOPICS.index("---") - 1
        if (j % 4 + j // 4) % 4 < 2:
            price, estimate = estimate, price

        def wording(options, i=i):
            return options[i % len(options)]

        final = wording(
            [
                f"{fee}结算额为{price}",
                f"双方核定{fee}为{price}",
                f"{fee}最终结算为{price}",
                f"结算单记载{fee}为{price}",
            ]
        )
        offer = wording(
            [
                f"{fee}暂估额为{estimate}",
                f"预算表暂估{fee}为{estimate}",
                f"初步预计{fee}为{estimate}",
                f"{fee}暂按{estimate}估算",
            ]
        )
        transfer = f"{a}向{b}{act}"
        rev = f"{b}向{a}{act}"
        earlier = f"{i % 11 + 1}月{1 + i % 8}日{x}"
        later = f"{i % 11 + 1}月{12 + i % 12}日{y}"
        if (j % 4 + 3 * (j // 4)) % 4 in (1, 2):
            earlier = f"{i % 11 + 1}月{24 + i % 5}日{x}"
            later = f"{i % 11 + 2}月{1 + i % 9}日{y}"
        order = wording([f"先{x}，后{y}", f"{x}早于{y}", f"{y}在{x}之后", f"{x}发生在{y}之前"])
        bad_order = order.replace(x, "_").replace(y, x).replace("_", y)

        # Reuse facts only within the same matter. Labels refer to the original
        # fact index until the final deterministic shuffle.
        def ask(clause, i=i, topic=topic):
            return [
                f"{topic}材料是否足以确认{clause}？",
                f"目前能否认定{clause}？",
                f"仅凭上述记录能断定{clause}吗？",
                f"原文能否证明{clause}？",
            ][(i // 2) % 4]

        checks = [
            (
                "fact",
                [final, offer, transfer],
                wording(
                    [
                        f"{fee}最终按多少结算？",
                        f"请核对{fee}的核定金额。",
                        f"结算时确认的{fee}是多少？",
                        f"{fee}以结算单为准是多少钱？",
                    ]
                ),
                final,
                [0],
                final.replace(price, estimate),
                [0],
            ),
            (
                "citation",
                [offer, final, later],
                wording(
                    [
                        f"哪条材料载明了{fee}的暂估金额？",
                        f"请引用预算表说明最初估计的{fee}。",
                        f"初步预计的{fee}是多少？附原文编号。",
                        f"列出{fee}的估算数及出处。",
                    ]
                ),
                offer,
                [0],
                offer,
                [1],
            ),
            (
                "role",
                [transfer, earlier, offer],
                wording(
                    [
                        f"按{topic}记录说明交付双方及内容。",
                        f"{topic}事项中谁向谁递交了什么？",
                        f"概述{topic}的交付行为，写明双方。",
                        f"结合{topic}说明提供方、接收方和交付物。",
                    ]
                ),
                transfer,
                [0],
                rev,
                [0],
            ),
            (
                "sequence",
                [earlier, later, final],
                wording(
                    [
                        f"在{topic}事项中，{y}与{x}的实际先后如何？",
                        f"请按日期比较{x}和{y}的先后。",
                        f"根据{topic}的两项日期说明{y}与{x}的顺序。",
                        f"按时间梳理{x}和{y}，引用两条记录。",
                    ]
                ),
                order,
                [0, 1],
                bad_order,
                [0, 1],
            ),
            (
                "abstention",
                [later, transfer, final],
                ask(unsupported),
                "材料不足",
                [],
                unsupported,
                [1],
            )
            if i % 2 == 0
            else (
                "abstention",
                [later, transfer, final],
                ask(transfer),
                transfer,
                [1],
                "材料不足",
                [],
            ),
        ]
        for kind, facts, question, good, refs, bad, bad_refs in checks:
            positions = sorted(range(len(facts)), key=lambda j: digest([topic, kind, j]))
            ev = {f"E{n}": facts[j] + "。" for n, j in enumerate(positions, 1)}

            def answer(text, indices, positions=positions):
                return text + "".join(f"[E{n}]" for n, j in enumerate(positions, 1) if j in indices)

            ids = {
                k: digest(["p19", k, topic, kind if k == "id" else "matter"])[:32]
                for k in p14_feedback.gov.IDS
            }
            yield {
                **ids,
                "error_kind": kind,
                "cross_case_training": True,
                "split": split,
                "prompt": p12.prompt_for({"question": question, "evidence": ev}),
                "chosen": answer(good, refs),
                "rejected": answer(bad, bad_refs),
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["demo"])
    for key in ("batch", "corpus", "p15-corpus"):
        parser.add_argument("--" + key, type=Path, required=True)
    print(json.dumps(demo(parser.parse_args()), ensure_ascii=False))
