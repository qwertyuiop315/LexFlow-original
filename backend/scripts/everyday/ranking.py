"""给办法排序：和手机端 Planner、Condition 用同一套规则，发布以前先在这里推演。"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Situation:
    """一件事眼下的情况。None 表示不知道，和它有关的条件一律不算成立。"""

    verdict: str | None = None
    media: frozenset[str] = frozenset()
    ploys: frozenset[str] = frozenset()
    replies: tuple[str, ...] = ()
    # 最后那次回话还没应对。
    unanswered: bool = False
    silent_days: int | None = None
    evidence_ready: float = 0.0
    missing_elements: frozenset[str] = frozenset()
    answers: Mapping[str, str] = field(default_factory=dict)
    known_facts: frozenset[str] = frozenset()
    amount: float | None = None
    tried: frozenset[str] = frozenset()
    days_to_limit: Mapping[str, int] = field(default_factory=dict)


def holds(condition: str, wanted: Any, now: Situation) -> bool:
    match condition:
        case "verdict_in":
            return now.verdict in wanted
        case "media":
            return wanted in now.media
        case "ploy":
            return wanted in now.ploys
        case "silent_days_gte":
            return now.silent_days is not None and now.silent_days >= wanted
        case "reply":
            return now.replies[-1:] == (wanted,)
        case "reply_times_gte":
            return now.replies.count(wanted["act"]) >= wanted["times"]
        case "evidence_ready_gte":
            return now.evidence_ready >= wanted
        case "evidence_ready_lt":
            return now.evidence_ready < wanted
        case "element_missing":
            return wanted in now.missing_elements
        case "element_ready":
            return wanted not in now.missing_elements
        case "fact_known":
            return wanted in now.known_facts
        case "fact_missing":
            return wanted not in now.known_facts
        case "answer":
            return now.answers.get(wanted["question"]) == wanted["is"]
        case "amount_gte":
            return now.amount is not None and now.amount >= wanted
        case "amount_lt":
            return now.amount is not None and now.amount < wanted
        case "tried":
            return wanted in now.tried
        case "not_tried":
            return wanted not in now.tried
        case "days_to_limit_lt":
            # 已经过了的期限不算「快到了」。
            left = now.days_to_limit.get(wanted["limit"])
            return left is not None and 0 <= left < wanted["days"]
    raise ValueError(f"不认识的条件：{condition}")


def matches(when: Mapping[str, Any], now: Situation) -> bool:
    return all(holds(name, wanted, now) for name, wanted in when.items())


@dataclass(frozen=True)
class Ranked:
    option: dict
    score: int
    reasons: list[dict]


# 对方刚回话，先走剧本为这种回话写的那一步，办过的除外。
FOLLOW = 20


def rank(book: dict, now: Situation) -> list[Ranked]:
    """把成立的规则加起来，分数相同先用轻的、快的。"""
    guide = next((g for g in book["replies"] if now.unanswered and g["act"] == now.replies[-1]), {})
    ranked = []
    for option in book["options"]:
        rules = [rule for rule in option["fit"] if matches(rule["when"], now)]
        if guide.get("suggest") == option["id"] and option["id"] not in now.tried:
            rules.append(
                {"when": {"reply": guide["act"]}, "score": FOLLOW, "because": guide["meaning"]}
            )
        ranked.append(Ranked(option, sum(rule["score"] for rule in rules), rules))
    return sorted(ranked, key=lambda r: (-r.score, r.option["stage"], r.option["wait_days"]))


# 至少要有这么像，才排到「只想弄清真假」前面。
CONFIDENT = 3


def suggest(
    playbooks: list[dict],
    general: str,
    text: str = "",
    media: str | None = None,
    ploys: frozenset[str] = frozenset(),
) -> list[str]:
    """按内容猜可能是哪类处境，像的排前面。"""

    def score(book: dict) -> int:
        if book["id"] == general:
            return CONFIDENT
        signals = book["signals"]
        return (
            sum(word["weight"] for word in signals["keywords"] if word["text"] in text)
            + signals["media"].get(media, 0)
            + sum(signals["ploys"].get(ploy, 0) for ploy in ploys)
        )

    return [book["id"] for book in sorted(playbooks, key=score, reverse=True)]
