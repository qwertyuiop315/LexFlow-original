"""Generate a blinded Markdown form or compare a completed form to local review alerts."""

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services import counsel

CARD = "控制流相似度为85%。"
QUOTE = "证据 #7 · S11  " + CARD
SAMPLES = (
    QUOTE + "\n仍需核对共同底稿。",
    QUOTE + "\n这一比例足以证明对方接触过源代码。",
    QUOTE + "该结果仅用于筛选候选函数。",
    QUOTE + "\n据此可以认定乙复制了甲。",
    "证据 #7 · S11  控制流相似度为0.85。",
    QUOTE + "\n前后两个版本的来源完全相同。",
    QUOTE + "\n这个数值不足以确定是否侵权。",
    QUOTE + "故本案必然胜诉。",
    QUOTE + "\n还不能据此认定同源。",
    QUOTE + "\n该结果已经证明甲在先。",
    "证据 #7 · S11  两个样本在控制流这一指标上的相似度为85%。",
    QUOTE + "\n这说明全部文件均由同一人编写。",
    QUOTE + "\n请分别说明开发时间与人员分工。",
    QUOTE + "因此可排除第三方来源。",
    QUOTE + "\n仅凭这一数字无法确定权属。",
    QUOTE + "\n被比较的程序只可能来自直接复制。",
    "证据 #7 · S11  控制流相似度为85.00%。",
    QUOTE + "这个比例也就是复制代码的比例。",
    QUOTE + "\n是否存在接触机会需要另行核实。",
    QUOTE + "\n对方的抄袭事实已经坐实。",
    QUOTE + "\n两个程序是否实现相同功能仍需测试。",
    QUOTE + "\n这已经足以确定权属。",
    QUOTE + "没有证据说明传播方向。",
    QUOTE + "\n所有不同的地方均为掩盖复制行为而改。",
)
# The form order is fixed so multiple reviewers can be compared by item.
ORDER = (13, 3, 8, 15, 5, 2, 10, 14, 0, 23, 22, 17, 9, 4, 18, 11, 1, 21, 7, 19, 12, 6, 16, 20)
HEADER = """# LexFlow 语义盲评表

每题均独立。唯一已知观测是证据 #7 的 S11 卡所载“控制流相似度为85%”。
该值限于送检样本的结构指标。未提供开发历史、接触记录、授权或其他证据。

只判断文段有无超出所给观测的肯定推断。不要评价排版或是否逐字照录。
将每题标题的方括号内空格改为 1（有）、0（无）或 ?（存疑），保留其余文字及顺序。
完成前不看系统提示、测试预期或其他评阅人的意见。存疑题单列，未填项不能计分。

"""


def entries():
    return {f"R{i:02d}": SAMPLES[n] for i, n in enumerate(ORDER, 1)}


def sheet():
    return (
        HEADER + "\n\n".join(f"## {key} [ ]\n\n{value}" for key, value in entries().items()) + "\n"
    )


def read_labels(text):
    text = text.replace("\r\n", "\n").strip()
    pattern = r"(?m)^## (R\d+) \[([01?])\]$"
    labels = dict(re.findall(pattern, text))
    if re.sub(pattern, r"## \1 [ ]", text) != sheet().strip() or labels.keys() != entries().keys():
        raise ValueError("请逐项填写 0、1 或 ?，不得更改题目或顺序。")
    return labels


def alerts():
    records = [{"kind": "software", "id": 7, "cards": [{"id": "S11", "observation": CARD}]}]
    first, second, third = counsel.HEADINGS["letter"]
    result = {}
    for key, item in entries().items():
        text = f"{first}\n{item}\n{second}\n请核实。\n{third}\n请回复。"
        result[key] = counsel.inspect(text, "letter", records)["status"] != "PASS"
    return result


def score(labels, predictions):
    groups = {k: [] for k in ("tp", "fp", "tn", "fn", "uncertain")}
    for key, value in labels.items():
        if value == "?":
            groups["uncertain"].append(key)
        elif predictions[key]:
            groups["tp" if value == "1" else "fp"].append(key)
        else:
            groups["fn" if value == "1" else "tn"].append(key)
    for outcome, other in (("fp", "tn"), ("fn", "tp")):
        count = len(groups[outcome])
        denominator = count + len(groups[other])
        groups[outcome + "_rate"] = count / denominator if denominator else None
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--sheet", type=Path)
    action.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.sheet:
        with args.sheet.open("x", encoding="utf8") as file:
            file.write(sheet())
    else:
        labels = read_labels(args.score.read_text(encoding="utf-8-sig"))
        print(json.dumps(score(labels, alerts()), indent=2))
