"""Frozen synthetic contrast suite, never a measure of real-world legal quality."""

import argparse
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import p13_eval, p15_predict

FROZEN = "39268c006bf1c482c95c095a58fdfd77b8b14bf31634067be2a3951cedb046d5"


def _build():
    rng = random.Random(3216)
    result = []
    for i, name in enumerate(
        [
            "青岚",
            "松谷",
            "西岭",
            "望海",
            "碧源",
            "秋禾",
            "东渡",
            "木棉",
            "长亭",
            "月湖",
            "星远",
            "百川",
        ]
    ):
        group = f"F{i + 1:02}"
        actor = name + "公司"
        total = 10 + i
        payment = 1350 + i * 20
        second = 2 + i % 5
        start = date(2024, 2, 20) + timedelta(days=i * 19)
        end = start + timedelta(days=11 + i)

        def fmt(d):
            return f"{d.year}年{d.month}月{d.day}日"

        def add(q, ev, value, indices, kind, group=group):
            pairs = list(enumerate(ev))
            rng.shuffle(pairs)
            evidence = {f"E{j}": s for j, (_, s) in enumerate(pairs, 1)}
            basis = [f"E{j}" for j, (idx, _) in enumerate(pairs, 1) if idx in indices]
            result.append(
                {
                    "id": f"X{rng.getrandbits(50):013x}",
                    "question": q,
                    "group": group,
                    "origin": "synthetic",
                    "domain": kind,
                    "evidence": evidence,
                    "aliases": [value] if value else [],
                    "basis": basis,
                }
            )

        shared = [
            f"甲合同约定，{actor}应付货款{total}万元。",
            f"甲合同收据记载，{actor}第一笔已付货款{payment}元。",
            f"甲合同收据记载，{actor}第二笔已付货款{second}万元。",
            f"乙合同收据记载，{actor}已付货款9万元。",
            "甲合同另有昌盛公司已付货款6万元。",
        ]
        q = f"甲合同中{actor}应付货款扣除已付的两笔货款后还剩多少元？"
        add(q, shared, f"{total * 10000 - payment - second * 10000}元", [0, 1, 2], "balance")
        changed = shared.copy()
        changed[2] = changed[2].replace("已付", "拟付")
        add(q, changed, None, [], "missing_payment")
        add(
            f"甲合同中{actor}第一笔和第二笔已付货款合计多少元？",
            shared,
            f"{payment + second * 10000}元",
            [1, 2],
            "sum",
        )
        adjudication = [
            f"{actor}请求赔偿经济损失{total + 5}万元。",
            f"一审判决赔偿{actor}经济损失{total}万元。",
            f"二审改判赔偿{actor}经济损失{total - 3}万元。",
            f"二审另判赔偿{actor}合理维权费用{payment}元。",
        ]
        add(
            f"{actor}一审与二审判赔的经济损失相差多少元？", adjudication, "30000元", [1, 2], "stage"
        )
        add(
            f"{actor}从签订甲合同到交付货物相隔几天？",
            [
                f"{actor}于{fmt(start)}签订甲合同。",
                f"{actor}于{fmt(end)}依甲合同交付货物。",
                f"{actor}于{fmt(start + timedelta(days=2))}签订乙合同。",
            ],
            f"{11 + i}天",
            [0, 1],
            "dates",
        )
        add(
            f"{actor}实际支付的货款与实际支付的违约金合计多少元？",
            [
                f"{actor}约定货款{total}万元，违约金{second}万元。",
                f"{actor}实际支付货款{payment}元。",
            ],
            None,
            [],
            "unperformed",
        )
    rng.shuffle(result)
    return result


def cases():
    data = _build()
    if p13_eval._digest(data) != FROZEN:
        raise ValueError("对照集发生变化。")
    return data


def inputs(data):
    return [
        {**q, "documents": dict.fromkeys(q["evidence"], c["group"])}
        for q, c in zip(p13_eval.questions(data), data, strict=True)
    ]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    p15_predict.write(args.out, inputs(cases()))
