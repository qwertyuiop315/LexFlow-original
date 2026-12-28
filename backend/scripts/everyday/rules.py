"""检查打分规则和期限，再把每个剧本从头推演到尾，确认不会没办法、也不会绕圈。"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import replace
from itertools import product

from scripts.everyday.pack import Pack
from scripts.everyday.ranking import Situation, rank

VERDICTS = ("declared", "clues", "captured", "nothing", "unclear")
STANCES = ("DONE", "AGREE", "PARTIAL", "ASK_MORE", "DELAY", "DENY", "REFUSE", "INFORM")
# 「办过了就不再推荐」的减分。加分全部加起来也不能超过它。
SPENT = -50
# 催过、对方答应过，期限重新算的依据。
RESTART_BASIS = "civil-195"


def ids(items: list[dict]) -> list[str]:
    return [item["id"] for item in items]


def duplicates(names: list[str], where: str) -> list[str]:
    return [
        f"{where}：{name} 出现了不止一次" for name, times in Counter(names).items() if times > 1
    ]


def _condition_problems(book: dict, when: dict) -> list[str]:
    options, elements, facts = ids(book["options"]), ids(book["elements"]), ids(book["facts"])
    answers = {question["id"]: ids(question["options"]) for question in book["questions"]}
    found = []
    for condition, wanted in when.items():
        if condition in {"tried", "not_tried"} and wanted not in options:
            found.append(f"没有 {wanted} 这个办法")
        if condition in {"element_missing", "element_ready"} and wanted not in elements:
            found.append(f"没有 {wanted} 这个要说清的事")
        if condition in {"fact_known", "fact_missing"} and wanted not in facts:
            found.append(f"没有 {wanted} 这个事实")
        if condition == "days_to_limit_lt" and wanted["limit"] not in ids(book["time_limits"]):
            found.append(f"没有 {wanted['limit']} 这个期限")
        if condition == "answer" and wanted["is"] not in answers.get(wanted["question"], []):
            found.append(f"问题 {wanted['question']} 没有 {wanted['is']} 这个选项")
    return found


def check_rules(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        for index, item in enumerate(book["nature"]):
            where = f"{book['id']}/nature/{index}"
            found += [
                f"{where}：{text}" for text in _condition_problems(book, item.get("when", {}))
            ]
        for option in book["options"]:
            where, rules = f"{book['id']}/{option['id']}/fit", option["fit"]
            for rule in rules:
                found += [f"{where}：{text}" for text in _condition_problems(book, rule["when"])]
            scores = [rule["score"] for rule in rules]
            if 0 in scores:
                found.append(f"{where}：分数是 0 的规则没有意义")
            if max(scores) <= 0:
                found.append(f"{where}：没有写什么情况下合适")
            if not any(r["when"] == {"tried": option["id"]} and r["score"] == SPENT for r in rules):
                found.append(f"{where}：没有写办过以后减 {-SPENT} 分，会反复推荐同一个办法")
            # 「没办过」才加的分，办过以后本来就没有了，不算进去。
            left = [r["score"] for r in rules if r["when"].get("not_tried") != option["id"]]
            if sum(score for score in left if score > 0) >= -SPENT:
                found.append(f"{where}：加分加起来太高，办过了还会再推荐")
            conditions = [json.dumps(rule["when"], sort_keys=True) for rule in rules]
            found += duplicates(conditions, where)
    return found


def openings(book: dict) -> Iterator[Situation]:
    """刚开始办时的各种情况：五种结论，配上一开始就要问的问题的每种回答。"""
    first = [question for question in book["questions"] if question.get("first")]
    choices = [[(question["id"], name) for name in ids(question["options"])] for question in first]
    for verdict, answers in product(VERDICTS, product(*choices)):
        yield Situation(
            verdict=verdict,
            answers=dict(answers),
            missing_elements=frozenset(ids(book["elements"])),
        )


def walk(book: dict, start: Situation, reply: str | None = None) -> list[str]:
    """每次都照首选办法做，直到没有新办法。[reply] 是对方每次的反应，None 是一直不回。"""
    now, done = start, []
    while (best := rank(book, now)[0]).score > 0:
        option = best.option
        if option["id"] in done:
            raise AssertionError(f"{book['id']} 在绕圈：{done}")
        done.append(option["id"])
        asked = option.get("direct", False)
        now = replace(
            now,
            tried=now.tried | {option["id"]},
            replies=now.replies + ((reply,) if reply and asked else ()),
            unanswered=bool(reply and asked),
            silent_days=option["wait_days"] if asked and not reply else now.silent_days,
        )
    return done


def check_walks(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        for start in openings(book):
            if not walk(book, start):
                case = "、".join([start.verdict or "", *start.answers.values()])
                found.append(f"{book['id']}：{case} 时没有一个办法合适")
    return found


def check_limits(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        dates = {fact["id"] for fact in book["facts"] if fact["kind"] == "date"}
        for limit in book["time_limits"]:
            where = f"{book['id']}/{limit['id']}"
            if limit["from"] not in dates:
                found.append(f"{where}：没有 {limit['from']} 这个日期")
            if not limit.keys() & {"years", "months", "days"}:
                found.append(f"{where}：没有写期限多长")
            if ("restarts_on" in limit) != (RESTART_BASIS in limit["laws"]):
                found.append(f"{where}：重新起算和依据的条文要一起写")
            if "civil-188" in limit["laws"] and "restarts_on" not in limit:
                found.append(f"{where}：三年期限可以重新起算，要写出来")
    return found
