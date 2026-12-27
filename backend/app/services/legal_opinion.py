"""Formal, deterministic legal-opinion rendering and quality checks."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

CHINESE_NUMERALS = "一二三四五六七八九十"
REQUIRED_SECTION_TITLES = (
    "一、声明与依据",
    "二、案件基本情况",
    "三、已确认事实",
    "四、争议焦点",
    "五、法律依据",
    "六、法律分析",
    "七、风险提示",
    "八、结论与建议",
    "九、保留事项",
)


@dataclass(frozen=True)
class LegalOpinionQuality:
    score: int
    issues: tuple[str, ...]
    checks: Mapping[str, bool]


def _strip_markdown(value: str) -> str:
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*(?:---+|___+|\*\*\*+)\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\[([^\]]+)]\(([^)]+)\)", r"\1", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"\1", text)
    text = re.sub(r"__([^_]+)__", r"\1", text)
    text = text.replace("```", "").replace("`", "")
    text = re.sub(r"^\s*[-*•·]\s+", "", text, flags=re.MULTILINE)
    return text


def normalize_legal_text(value: object, *, ensure_period: bool = False) -> str:
    """Remove model formatting artifacts and normalize Chinese punctuation."""

    text = _strip_markdown(str(value or ""))
    text = "".join(
        char
        for char in text
        if unicodedata.category(char) != "So" and char not in {"→", "⇒", "◆", "◇", "■", "□"}
    )
    text = text.replace("……", "。").replace("......", "。").replace("…", "。")
    text = re.sub(r"。{2,}", "。", text)
    text = re.sub(r"；{2,}", "；", text)
    text = re.sub(r"，{2,}", "，", text)
    text = re.sub(r"、{2,}", "、", text)
    text = re.sub(r"[。；，、]+[。；]", "。", text)
    text = re.sub(r"[；，、]+(?=[。！？])", "", text)
    text = re.sub(r"\.{2,}", "。", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if ensure_period and text and text[-1] not in "。！？；：）】》":
        text += "。"
    return text


def _formal_items(items: Iterable[object], *, empty: str) -> str:
    cleaned = [normalize_legal_text(item, ensure_period=True) for item in items]
    cleaned = [item for item in cleaned if item]
    if not cleaned:
        return normalize_legal_text(empty, ensure_period=True)
    return "\n".join(
        f"（{CHINESE_NUMERALS[index]}）{item}" for index, item in enumerate(cleaned[:10])
    )


def _formal_analyses(items: Sequence[Mapping[str, object]]) -> str:
    rendered: list[str] = []
    for index, item in enumerate(items[:10]):
        title = normalize_legal_text(item.get("title") or f"争议焦点{index + 1}")
        body = normalize_legal_text(item.get("analysis"), ensure_period=True)
        rendered.append(f"（{CHINESE_NUMERALS[index]}）关于{title}\n{body or '尚待律师补充分析。'}")
    return "\n\n".join(rendered) or "尚无经律师确认的逐项法律分析。"


def build_formal_legal_opinion(
    *,
    case_title: str,
    claimant: str,
    respondent: str,
    case_summary: str,
    facts: Sequence[str],
    issues: Sequence[Mapping[str, object]],
    legal_basis: Sequence[str],
    analyses: Sequence[Mapping[str, object]],
    risk_summary: str,
    recommendations: Sequence[str],
) -> str:
    """Render plain-text work product with no Markdown or decorative symbols."""

    title = normalize_legal_text(case_title) or "相关法律事项"
    claimant_text = normalize_legal_text(claimant) or "待核实"
    respondent_text = normalize_legal_text(respondent) or "待核实"
    summary = (
        normalize_legal_text(case_summary, ensure_period=True) or "案件基本情况以已确认材料为准。"
    )
    issue_items = []
    for item in issues:
        issue_title = normalize_legal_text(item.get("title") or "待核实争点")
        description = normalize_legal_text(item.get("description"), ensure_period=True)
        issue_items.append(f"{issue_title}。{description}" if description else issue_title)

    sections = [
        f"关于{title}的法律意见书",
        "",
        "致：委托人",
        "",
        "本意见书根据现有案件材料、已确认事实及已核验法律依据形成，供承办律师审阅、修改并签发。",
        "",
        "一、声明与依据",
        "本意见书以系统中已确认的材料版本、事实版本、争议焦点和法律研究结果为基础。对尚未核验的事实、证据及法律来源，不作为确定结论的依据。",
        "",
        "二、案件基本情况",
        f"委托方或申请人：{claimant_text}。",
        f"相对方或被申请人：{respondent_text}。",
        summary,
        "",
        "三、已确认事实",
        _formal_items(facts, empty="尚无已确认事实，需由承办律师补充核验。"),
        "",
        "四、争议焦点",
        _formal_items(issue_items, empty="争议焦点尚待承办律师确认。"),
        "",
        "五、法律依据",
        _formal_items(legal_basis, empty="法律依据以已采用并经核验的法律研究来源为准。"),
        "",
        "六、法律分析",
        _formal_analyses(analyses),
        "",
        "七、风险提示",
        normalize_legal_text(risk_summary, ensure_period=True),
        "",
        "八、结论与建议",
        _formal_items(recommendations, empty="请结合证据核验结果和最新裁审口径确定后续方案。"),
        "",
        "九、保留事项",
        "本意见书仅针对当前材料所反映的法律事项出具。若案件事实、证据状态、法律规范或裁审口径发生变化，相关结论应当重新评估。",
        "",
        "以上意见，谨供审阅。",
        "",
        "承办律师：待填写",
        "律师事务所：待填写",
        "出具日期：待填写",
    ]
    return normalize_legal_text("\n".join(sections))


def inspect_legal_opinion(value: str) -> LegalOpinionQuality:
    issues: list[str] = []
    markdown_clean = not bool(
        re.search(r"(^|\n)\s*#{1,6}\s|\*\*|__|```|`|(^|\n)\s*[-*•]\s+", value)
    )
    punctuation_clean = not bool(re.search(r"[。！？；：，、]{2,}|\.{2,}", value))
    sections_complete = all(title in value for title in REQUIRED_SECTION_TITLES)
    placeholders_present = all(
        label in value for label in ("承办律师：", "律师事务所：", "出具日期：")
    )
    if not markdown_clean:
        issues.append("仍含 Markdown 或项目符号")
    if not punctuation_clean:
        issues.append("存在重复或冲突标点")
    if not sections_complete:
        issues.append("正式意见书章节不完整")
    if not placeholders_present:
        issues.append("缺少签发信息栏")
    score = max(0, 100 - 25 * len(issues))
    return LegalOpinionQuality(
        score=score,
        issues=tuple(issues),
        checks={
            "markdown_clean": markdown_clean,
            "punctuation_clean": punctuation_clean,
            "sections_complete": sections_complete,
            "signature_fields_present": placeholders_present,
        },
    )
