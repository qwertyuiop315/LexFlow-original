"""Read-only interpretation of completed, server-verified measurements."""

import hashlib
import json

# 归档时会把证据卡一起存下，之后逐字核对。措辞要改就加一个版本，旧记录仍按当时的措辞核对。
FIRST = "lexflow.evidence-cards.v1"
VERSION = "lexflow.evidence-cards.v2"
BANDS = {"high": "偏高", "low": "偏低", "uncertain": "说不准", "insufficient": "样本不够"}
TIPS = {
    "source": "先核对原件来源和检测范围，再阅读模型分数。",
    "limits": "先复查未覆盖、排除或不一致的样本，再决定是否需要补充材料。",
    "locate": "先按证据卡中的定位回看原件，再记录人工意见。",
}


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def cards_for(result, version=VERSION):
    if version not in (FIRST, VERSION):
        raise ValueError("不认识的证据卡版本")
    if result.get("state") != "complete":
        raise ValueError("仅可解释已完成的记录")
    cards = []

    def card(observation, support, limit):
        cards.append(
            {
                "id": f"E{len(cards) + 1}",
                "observation": observation,
                "support": support,
                "limit": limit,
            }
        )

    def show(value):
        return "未提供" if value is None else str(value)

    if "comparisons" in result:
        reading = "先区分单点匹配与连续对应片段。覆盖比例描述待比视频的采样范围，不是侵权比例。"
        for i, item in enumerate(result["comparisons"], 1):
            n = item.get("matched_samples")
            card(
                f"待比视频 {i}：采样 {show(item.get('compared_samples'))} 点，匹配 {show(n)} 点；估算覆盖比例 {show(item.get('suspect_coverage_estimate'))}。",
                "采样画面中存在视觉对应。" if n else "本记录未提供阳性匹配证据。",
                "采样不是逐帧检查；对应关系不证明权属、授权或侵权。",
            )
            for point in item.get("sample_correspondences", [])[:1]:
                card(
                    f"匹配示例：原片 {show(point.get('source_time'))} 秒 ↔ 待比视频 {i} 的 {show(point.get('suspect_time'))} 秒；感知哈希相似度 {show(point.get('phash_similarity'))}，颜色相似度 {show(point.get('color_similarity'))}，几何一致性 {show(point.get('geometric_consistency'))}，几何内点 {show(point.get('inliers'))}。",
                    "这些指标描述同一采样画面的对应关系。",
                    "指标不是独立投票，也不是权属概率。",
                )
            for s in item.get("segments", []):
                card(
                    f"原片 {s['source_start']}–{s['source_end']} 秒 ↔ 待比视频 {i} 的 {s['suspect_start']}–{s['suspect_end']} 秒。",
                    "这些采样点形成可回看的对应片段。",
                    "区间是采样估计，不是精确剪辑边界。",
                )
        originals = [x["sha256"] for x in [result["source"], *result["suspects"]]]
    else:
        originals = [result["source_sha256"]]
        summary = result["summary"]
        audio = result["kind"] == "audio"
        bands = {
            "high": "有效样本提示合成线索。",
            "low": "有效样本未见稳定合成信号。",
            "uncertain": "不能形成一致判断，需人工复核。",
            "insufficient": "适用证据不足。",
        }
        if audio:
            reading = (
                "有效语音不足时，应先看排除原因，不能把未评分的片段当成真人语音。"
                if summary.get("band") == "insufficient"
                else "先区分被排除的片段和已评分片段；单段分数不能用于确认说话人。"
            )
        elif result.get("cross_check", {}).get("opposed_samples"):
            reading = (
                "同一采样上存在一高一低的模型意见。平均它们会掩盖分歧，应分别核对该帧及其上下文。"
            )
        else:
            reading = "模型描述的是被检查画面的视觉线索；高低分都不能代替对原件出处的核对。"
        limit = (
            "不能确认说话人身份或仿声来源。"
            if audio
            else "不能证明素材真实，也不能判断授权或侵权。"
        )
        band = summary.get("band")
        if version != FIRST:
            band = BANDS.get(band, band)
            if audio:
                # 真人录音也常得高分，所以声音的分数偏哪边都不算线索。
                bands |= dict.fromkeys(("high", "low"), "支持不了任何一边：真人录音也常得高分。")
        card(
            f"检测档位 {show(band)}；高分 {show(summary.get('high'))}，低分 {show(summary.get('low'))}，待定 {show(summary.get('uncertain'))}。",
            bands.get(summary.get("band"), "档位未知，须查阅原记录。"),
            limit,
        )
        if audio:
            card(
                f"有效覆盖比例 {show(summary.get('coverage'))}；排除 {show(summary.get('excluded'))} 段。",
                "仅有效片段参与汇总。",
                "排除片段不能按低风险计入。",
            )
        else:
            sampling = result.get("sampling", {})
            card(
                f"计划采样 {show(sampling.get('requested'))}，完成 {show(sampling.get('completed'))}，排除 {show(sampling.get('excluded'))}。",
                "结论限于本次适用采样。",
                "未分析的区域不能据此作出判断。",
            )
            cross = result.get("cross_check")
            if cross:
                card(
                    f"双模型一致采样 {show(cross.get('agreement_samples'))}，明显对立采样 {show(cross.get('opposed_samples'))}。",
                    "应分别查看两个模型的分数。",
                    "一致不等于正确，分数不能平均成真实性概率。",
                )
        samples = result.get("segments" if audio else "frames", [])
        # A bounded navigation aid, not a substitute for the complete timeline.
        ranked = sorted(
            samples,
            key=lambda s: (s.get("band") not in ("uncertain", "excluded"), s.get("band") != "high"),
        )
        for s in ranked[:3]:
            where = f"{s.get('start')}–{s.get('end')} 秒" if audio else f"{show(s.get('time'))} 秒"
            scores = s.get("model_scores") or {
                "分数": s.get("score" if audio else "synthetic_score")
            }
            card(
                f"复核定位 {where}：" + "，".join(f"{k}={show(v)}" for k, v in scores.items()),
                "这是用于回看的单个样本。",
                "最多列出三个定位点，不代表完整时间线。",
            )
    return {
        "schema": version,
        "run_id": result["id"],
        "result_sha256": result["result_sha256"],
        "original_sha256": originals,
        "reading": reading,
        "cards": cards,
    }


def verified_base(artifact, payload, result=None):
    from . import forensic_runs, video_comparison

    run_id = payload["run_id"]
    comparison = payload.get("schema_version") == "lexflow.video-comparison.v1"
    if result is None:
        result = (
            video_comparison.read_result(run_id, verify_originals=True)
            if comparison
            else forensic_runs.get_run(run_id, verify_original=True)
        )
    source = result["source"]["sha256"] if comparison else result["source_sha256"]
    if (
        result["id"] != run_id
        or source != artifact.source_sha256
        or result["result_sha256"] != artifact.derived_sha256
    ):
        raise ValueError("检测记录与归档不一致")
    stored = payload["evidence_cards"]
    base = cards_for(result, stored["schema"])
    if base != stored:
        raise ValueError("证据卡与检测记录不一致")
    return base


def edition(base, tip="locate"):
    tips = TIPS
    if base.get("schema") == "lexflow.origin.cards.v1":
        tips = {
            "locate": base["next"],
            "source": "先核对原件摘要、取得过程和版本时间线，再检查创作记录。",
            "limits": "优先核对未覆盖部分、模型分歧和其他解释，保留不能判断的事项。",
        }
    if base.get("schema") == "lexflow.software.cards.v1":
        tips = {
            "source": "先核对源码版本、授权范围和共同上游，再检查未被上游解释的部分。",
            "limits": "先核查未解析文件、指纹数量上限及间接调用，再对照函数体结构与局部片段。",
            "locate": "先在双栏中核对起始行及上下文，再回到原件检查完整函数和调用方。",
        }
    value = {**base, "tip": tip, "suggestion": tips[tip]}
    return {**value, "sha256": digest(value)}


def adopted_lines(report):
    return [
        f"记录 {report['run_id']}；解释版本 {report['sha256']}；结果 SHA-256：{report['result_sha256']}",
        *[
            f"[{c['id']}] 观测：{c['observation']} 支持：{c['support']} 边界：{c['limit']}"
            for c in report["cards"]
        ],
        "读法：" + report["reading"],
        "复核建议：" + report["suggestion"],
    ]


def suggest_edition(base, generate):
    """LLM selects an approved advice template, never supplies measurements or prose."""
    try:
        raw = generate()
        choice = json.loads(raw)
        if not isinstance(choice, dict) or set(choice) != {"tip"} or choice["tip"] not in TIPS:
            raise ValueError("invalid selector")
        return {"mode": "llm_selected", "explanation": edition(base, choice["tip"])}
    except (TypeError, ValueError):
        return {"mode": "rule_fallback", "explanation": edition(base)}
