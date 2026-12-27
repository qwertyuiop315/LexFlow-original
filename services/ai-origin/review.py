"""Keep original measurements separate from provenance and risk interpretation."""

import math


def union(ranges):
    merged = []
    for a, b in sorted(ranges):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return merged


def summarize(record):
    points = record["points"]
    duration = record["duration"]
    audio = record["kind"] == "audio"
    valid = []
    conflicts = []
    for p in points:
        t = p["start"]
        if (
            not math.isfinite(t)
            or not 0 <= t <= duration
            or (audio and not t < p["end"] <= duration)
        ):
            raise ValueError("invalid position")
        if not p["scores"]:
            continue
        valid.append(p)
        scores = p["scores"].values()
        if min(scores) <= 0.2 and max(scores) >= 0.8:
            conflicts.append(
                dict(start=t, reason="同一采样帧的模型分数分别落入高、低区间")
            )
    spans = []
    if audio:
        spans = union((p["start"], p["end"]) for p in valid)
        opposed = union(
            (max(h["start"], low["start"]), min(h["end"], low["end"]))
            for h in valid
            if h["band"] == "high"
            for low in valid
            if low["band"] == "low"
            and max(h["start"], low["start"]) < min(h["end"], low["end"])
        )
        conflicts.extend(
            dict(start=a, end=b, reason="高分与低分语音窗重叠，需听辨完整上下文")
            for a, b in opposed
        )
    seconds = sum(b - a for a, b in spans)
    return dict(
        valid=len(valid),
        total=len(points),
        valid_ranges=spans,
        seconds=round(seconds, 4) if audio else None,
        time_coverage=round(seconds / duration, 6) if audio and duration > 0 else None,
        generation_coverage=None,
        conflicts=conflicts,
        gap="分数阈值未经过业务盲测验证，无法评估生成覆盖率。"
        + (
            "排除的窗口不单独计入有效时长。"
            if audio
            else "整图分数无法推算局部面积。"
            if record["kind"] == "image"
            else "离散帧不能推算视频生成时长，画面检测不覆盖音轨。"
        ),
    )


def enrich(analysis, record):
    analysis["credentials"] = [
        s for s in analysis["signals"] if s["source"].lower() == "c2pa"
    ]
    analysis["metadata"] = [
        s for s in analysis["signals"] if s["source"].lower() != "c2pa"
    ]
    analysis["record"] = record
    analysis["coverage"] = summarize(record) if record else None
    card = analysis["card"]
    card["alternative"] = (
        "转码、平台压缩或编辑可能改变来源字段和模型响应。历史素材的声明仅适用于对应素材。"
    )
    card["next"] = (
        "先核查凭证异常与历史素材，再回看分歧位置，最后补充原始工程或录制记录。"
    )
    if record:
        card["support"] = (
            "模型记录与本次核验材料的 SHA-256 一致，可按采样位置复核。模型分数不用于确认生成工具。"
        )
        if not analysis["coverage"]["valid"]:
            card["support"] = "模型没有有效采样，仅可核查来源字段和排除原因。"
    else:
        card["support"] += " 本次未引用模型记录。"
    return analysis
