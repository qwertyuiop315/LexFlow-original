"""Case-type-aware quality rules for lawyer-reviewable legal issues."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any


class IssueQualityError(ValueError):
    def __init__(self, message: str, *, code: str = "issue_quality_validation_failed") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class IssueQualityPolicy:
    issue_types: tuple[str, ...]
    default_issue_type: str
    max_issues: int = 6


POLICIES: tuple[tuple[tuple[str, ...], IssueQualityPolicy], ...] = (
    (
        ("劳动", "仲裁"),
        IssueQualityPolicy(
            issue_types=(
                "劳动关系",
                "劳动报酬",
                "解除与终止",
                "工伤与社会保险",
                "程序",
                "一般法律争点",
            ),
            default_issue_type="一般法律争点",
        ),
    ),
    (
        ("建设工程", "施工", "合同"),
        IssueQualityPolicy(
            issue_types=(
                "合同成立与效力",
                "履行与违约",
                "工程价款",
                "解除与终止",
                "程序",
                "一般法律争点",
            ),
            default_issue_type="一般法律争点",
        ),
    ),
    (
        ("知识产权", "著作权", "商标", "专利"),
        IssueQualityPolicy(
            issue_types=("权利归属", "侵权成立", "损害赔偿", "抗辩", "程序", "一般法律争点"),
            default_issue_type="一般法律争点",
        ),
    ),
)

GENERIC_TITLE_PATTERNS = (
    re.compile(r"^(?:本案)?事实(?:是否|是什么|情况如何)"),
    re.compile(r"^(?:本案)?争议焦点(?:是什么|有哪些)?$"),
    re.compile(r"^(?:双方|当事人)是否存在争议$"),
    re.compile(r"^(?:请|需要)?结合事实(?:进行)?分析$"),
    re.compile(r"^(?:需要|应当)提交哪些证据$"),
    re.compile(r"^下一步(?:怎么做|行动)$"),
)


def policy_for_case_type(case_type: str) -> IssueQualityPolicy:
    value = (case_type or "").strip()
    for keywords, policy in POLICIES:
        if any(keyword in value for keyword in keywords):
            return policy
    return IssueQualityPolicy(
        issue_types=("请求权基础", "责任成立", "抗辩", "程序", "一般法律争点"),
        default_issue_type="一般法律争点",
    )


def normalize_issue_candidates(
    candidates: Iterable[dict[str, Any]],
    *,
    fact_ids: set[str],
    case_type: str,
) -> list[dict[str, Any]]:
    policy = policy_for_case_type(case_type)
    merged: dict[str, dict[str, Any]] = {}
    errors: list[str] = []

    for index, candidate in enumerate(candidates):
        title = _question_title(candidate.get("title"))
        if not title:
            errors.append(f"第 {index + 1} 项缺少争点标题")
            continue
        compact_title = _compact(title)
        if any(
            pattern.search(compact_title) or pattern.search(compact_title.removeprefix("是否"))
            for pattern in GENERIC_TITLE_PATTERNS
        ):
            errors.append(f"第 {index + 1} 项是泛化标题")
            continue

        issue_type = str(candidate.get("issue_type") or "").strip()
        if issue_type not in policy.issue_types:
            errors.append(f"第 {index + 1} 项争点类型不适用于当前案件类型")
            continue
        related = _unique_strings(candidate.get("related_fact_ids"), allowed=fact_ids)
        elements = _unique_strings(candidate.get("elements"), limit=8)
        burden = _unique_strings(candidate.get("burden_of_proof"), limit=8)
        if not related:
            errors.append(f"第 {index + 1} 项没有关联已确认事实")
        if not elements:
            errors.append(f"第 {index + 1} 项缺少构成要件")
        if not burden:
            errors.append(f"第 {index + 1} 项缺少举证责任")
        if not related or not elements or not burden:
            continue

        key = (
            _compact(title)
            .rstrip("？?")
            .replace("是否", "")
            .replace("能否", "")
            .replace("应否", "")
        )
        description = str(candidate.get("description") or "").strip()
        if "待裁判的法律问题" not in description:
            description = f"待裁判的法律问题：{description or title.rstrip('？?')}。"
        item = {
            "title": title,
            "description": description,
            "analysis_hint": str(candidate.get("analysis_hint") or "").strip()
            or "围绕构成要件、举证责任和抗辩逐项核验。",
            "issue_type": issue_type,
            "elements": elements,
            "burden_of_proof": burden,
            "importance": str(candidate.get("importance") or "中").strip()
            if str(candidate.get("importance") or "中").strip() in {"高", "中", "低"}
            else "中",
            "related_fact_ids": related,
        }
        previous = merged.get(key)
        if previous:
            previous["related_fact_ids"] = _unique_strings(
                [*previous["related_fact_ids"], *related], allowed=fact_ids
            )
            previous["elements"] = _unique_strings([*previous["elements"], *elements], limit=8)
            previous["burden_of_proof"] = _unique_strings(
                [*previous["burden_of_proof"], *burden], limit=8
            )
            if item["description"] not in previous["description"]:
                previous["description"] += f"；{item['description']}"
        else:
            merged[key] = item

    if errors:
        raise IssueQualityError("；".join(errors))
    result = list(merged.values())[: policy.max_issues]
    if not result:
        raise IssueQualityError("未形成可供人工采用的法律争点")
    return result


def _question_title(value: Any) -> str:
    title = re.sub(r"\s+", " ", str(value or "").strip()).rstrip("。；;")
    if not title:
        return ""
    if not any(marker in title for marker in ("是否", "能否", "应否", "可否", "能不能")):
        title = f"是否{title}"
    return title if title.endswith(("？", "?")) else f"{title}？"


def _compact(value: str) -> str:
    return re.sub(r"\s+", "", value).lower()


def _unique_strings(values: Any, *, allowed: set[str] | None = None, limit: int = 8) -> list[str]:
    if not isinstance(values, (list, tuple, set)):
        return []
    result: list[str] = []
    for value in values:
        item = str(value or "").strip()
        if not item or (allowed is not None and item not in allowed) or item in result:
            continue
        result.append(item)
        if len(result) >= limit:
            break
    return result
