"""Validate a threshold using disjoint project groups supplied by the reviewer."""

import csv
import io
import math
from hashlib import sha256


def rates(rows, cut):
    positive = sum(label for score, label in rows)
    negative = len(rows) - positive
    tp = sum(score >= cut and label == 1 for score, label in rows)
    fp = sum(score >= cut and label == 0 for score, label in rows)

    def interval(k, n):
        if not n:
            return None
        z = 1.96
        p = k / n
        center = p + z * z / (2 * n)
        radius = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)
        return [
            max(0, (center - radius) / (1 + z * z / n)),
            min(1, (center + radius) / (1 + z * z / n)),
        ]

    return {
        "tp": tp,
        "fp": fp,
        "fn": positive - tp,
        "tn": negative - fp,
        "recall": tp / positive,
        "precision": tp / (tp + fp) if tp + fp else None,
        "false_positive_rate": fp / negative,
        "precision_interval": interval(tp, tp + fp),
        "recall_interval": interval(tp, positive),
    }


def calibrate(data):
    if len(data) > 1024 * 1024:
        raise ValueError("标注文件限 1 MiB。")
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames != ["project", "pair", "split", "score", "label"]:
        raise ValueError("表头应为 project,pair,split,score,label。")
    rows = {"train": [], "test": []}
    groups = {}
    pairs = set()
    for row in reader:
        if len(pairs) >= 10000 or None in row or not all(row.values()):
            raise ValueError("最多 10000 条样本，请检查缺失或多余列。")
        project, pair, split, value, label = [item.strip() for item in row.values()]
        if (
            not project
            or not pair
            or pair in pairs
            or split not in rows
            or groups.setdefault(project, split) != split
        ):
            raise ValueError("请检查重复样本编号、空项目名、分组名称或跨组重复项目。")
        score = float(value)
        if not 0 <= score <= 1 or label not in ("0", "1"):
            raise ValueError("分数应在 0 到 1 之间，标签只能为 0 或 1。")
        pairs.add(pair)
        rows[split].append((score, int(label)))
    for values in rows.values():
        if min(sum(y for _, y in values), sum(1 - y for _, y in values)) < 10:
            raise ValueError("训练组和验证组各需至少 10 个正例和 10 个负例。")
    # Training only. Prefer the stricter threshold when balanced accuracy ties.
    train = rows["train"]
    positives = sum(y for _, y in train)
    negatives = len(train) - positives
    tp = fp = 0
    best = (-1, None)
    ordered = sorted(train, reverse=True)
    for i, (score, label) in enumerate(ordered):
        tp += label
        fp += 1 - label
        if i + 1 == len(ordered) or ordered[i + 1][0] != score:
            benefit = tp * negatives - fp * positives
            if benefit > best[0]:
                best = (benefit, score)
    if best[0] <= 0:
        raise ValueError("训练组的分数无法区分正负样本，不推荐阈值。")
    return {
        "threshold": best[1],
        "train": len(train),
        "test": len(rows["test"]),
        "projects": len(groups),
        "validation": rates(rows["test"], best[1]),
        "sha256": sha256(data).hexdigest(),
        "limit": "验证组按样本对估计，区间为 Wilson 95% 区间。项目内样本相关时可能低估不确定性。阈值只适用于同一指标和同类样本。",
    }
