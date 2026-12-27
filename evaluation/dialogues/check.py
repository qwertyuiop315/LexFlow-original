#!/usr/bin/env python3
"""校验评测对话的格式和标注，并按 README 的时间约定表重算 due_date。

用法：python3 evaluation/dialogues/check.py [对话目录]
默认检查脚本旁边的 samples/。有错误，或者一个文件都没找到时，退出码为 1。
"""

from __future__ import annotations

import argparse
import calendar
import json
import re
import sys
import unicodedata
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

SOURCES = ("real", "written")
PLAYBOOKS = ("rent-deposit", "wage", "refund", "prepaid-card", "loan", "other")
APPS = ("wechat", "qq", "dingtalk", "sms", "shop")
SPEAKERS = ("me", "other", "system")
ACTS = ("PROMISE", "ADMIT", "DELAY", "REFUSE", "PARTIAL",
        "DENY", "DEMAND", "AGREE", "INFORM", "CHAT")
DIALOGUE_KEYS = {"id", "source", "playbook", "app", "title", "group", "anchor", "messages"}
MESSAGE_KEYS = {"speaker", "name", "text", "time", "act"}
PROMISE_KEYS = {"by", "what", "amount", "due_text", "due_date"}
MIN_MESSAGES, MAX_MESSAGES = 8, 18

OUT_OF_TABLE = "表外说法（due_date 应为 null）"
NO_DUE_TEXT = "没说时间"

# 春节没有简单算式，按已公布的历法列出；超出范围按「换算不出」处理。
SPRING_FESTIVAL = (
    date(2026, 2, 17), date(2027, 2, 6), date(2028, 1, 26), date(2029, 2, 13), date(2030, 2, 3),
)


# ---------- 时间说法换算 ----------

CN_DIGITS = {c: i for i, c in enumerate("零一二三四五六七八九")} | {"两": 2, "俩": 2}
WEEKDAYS = {c: i for i, c in enumerate("一二三四五六日")} | {"天": 6}


def to_int(text: str) -> int | None:
    """把 1–99 的中文数字或阿拉伯数字转成整数；「两三」「三五」这类范围取较大的数。"""
    if re.fullmatch(r"[0-9]+", text):
        return int(text)
    if len(text) == 2 and "十" not in text:
        low, high = CN_DIGITS[text[0]], CN_DIGITS[text[1]]
        return high if high == low + 1 or (low, high) == (3, 5) else None
    if "十" in text:
        tens, _, ones = text.partition("十")
        if len(tens) > 1 or len(ones) > 1 or "十" in ones:
            return None
        return (CN_DIGITS[tens] if tens else 1) * 10 + (CN_DIGITS[ones] if ones else 0)
    return CN_DIGITS[text] if len(text) == 1 else None


def safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def month_shift(day: date, months: int) -> tuple[int, int]:
    index = day.year * 12 + day.month - 1 + months
    return index // 12, index % 12 + 1


def month_end(day: date, months: int = 0) -> date:
    year, month = month_shift(day, months)
    return date(year, month, calendar.monthrange(year, month)[1])


def add_days(day: date, days: int | None) -> date | None:
    return None if days is None else day + timedelta(days=days)


def add_months(day: date, months: int | None) -> date | None:
    if months is None:
        return None
    last = month_end(day, months)
    return last.replace(day=min(day.day, last.day))


def add_workdays(day: date, count: int | None) -> date | None:
    if count is None:
        return None
    while count > 0:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def weekday_in(day: date, weeks: int, weekday: int) -> date:
    return day + timedelta(days=weeks * 7 + weekday - day.weekday())


def coming_weekday(day: date, weekday: int) -> date:
    target = weekday_in(day, 0, weekday)
    return target if target >= day else target + timedelta(days=7)


def day_in_month(day: date, number: int | None, months: int = 0) -> date | None:
    if number is None:
        return None
    year, month = month_shift(day, months)
    return safe_date(year, month, number)


def coming_day_of_month(day: date, number: int | None) -> date | None:
    if number is None:
        return None
    return day_in_month(day, number, 0 if number >= day.day else 1)


def coming_month_day(day: date, month: int | None, number: int | None) -> date | None:
    if month is None or number is None:
        return None
    target = safe_date(day.year, month, number)
    return target if target is None or target >= day else safe_date(day.year + 1, month, number)


def before_spring_festival(day: date) -> date | None:
    return next((f - timedelta(days=1) for f in SPRING_FESTIVAL if f > day), None)


NUM = r"([0-9]{1,3}|[一二两俩三四五六七八九十]+)"
RANGE = r"(?:(?:[0-9]{1,3}|[一二两三四五六七八九十]+)[-~到至])?"
BEFORE = r"(?:之前|以前|前)?"
WITHIN = r"(?:之内|以内|内)"
# 落到某一天的说法后面可以再带钟点，如「周五下午 5 点前」「明天下班前」，不影响日期。
CLOCK = (r"(?:凌晨|早上|上午|中午|下午|傍晚|晚上)?"
         r"(?:(?:[0-9]{1,2}|[一二两三四五六七八九十]+)点(?:半|钟|[0-9]{1,2}分?)?|[0-9]{1,2}:[0-9]{2})?"
         r"(?:下班)?" + BEFORE)
THIS = r"(?:这个?|本)?"

# (约定表里的行, 正则, 换算)。整句匹配，所以「退租后 7 天内」不会被当成「7 天内」。
RULES = [
    ("今天/今晚/马上/立刻/一会儿/待会/晚点",
     rf"今[天晚]{CLOCK}|今天{WITHIN}|马上|立[刻马]|[一待等]会儿?|晚点儿?",
     lambda d, m: d),
    ("明天", rf"明[天早晚]{CLOCK}", lambda d, m: add_days(d, 1)),
    ("后天", rf"后天{CLOCK}", lambda d, m: add_days(d, 2)),
    ("大后天", rf"大后天{CLOCK}", lambda d, m: add_days(d, 3)),
    ("这两天", rf"这两天{WITHIN}?", lambda d, m: add_days(d, 2)),
    ("过两天/过几天", r"过[两几]天", lambda d, m: add_days(d, 3)),
    ("N 小时内", rf"{RANGE}{NUM}个?小时(?:{WITHIN}|之后|以后|后)",
     lambda d, m: add_days(d, None if (n := to_int(m[1])) is None else -(-n // 24))),
    ("N 天内/N 天之内/N 天后", rf"{RANGE}{NUM}天(?:{WITHIN}|之后|以后|后)?",
     lambda d, m: add_days(d, to_int(m[1]))),
    ("N 个工作日内", rf"{RANGE}{NUM}个?工作日(?:{WITHIN}|之后|以后|后)?",
     lambda d, m: add_workdays(d, to_int(m[1]))),
    ("一周内/一个星期内/两周内", rf"{NUM}(?:周|个?星期)(?:{WITHIN}|之后|以后|后)",
     lambda d, m: add_days(d, (n := to_int(m[1])) and n * 7)),
    ("半个月内", rf"半个?月{WITHIN}", lambda d, m: add_days(d, 15)),
    ("一个月内", rf"{NUM}个月{WITHIN}", lambda d, m: add_months(d, to_int(m[1]))),
    ("周五/星期五/这周五", rf"{THIS}周([一二三四五六日天]){CLOCK}",
     lambda d, m: coming_weekday(d, WEEKDAYS[m[1]])),
    ("下周三", rf"下个?周([一二三四五六日天]){CLOCK}",
     lambda d, m: weekday_in(d, 1, WEEKDAYS[m[1]])),
    ("下周（不带星期几）", rf"下个?(?:周|星期){WITHIN}?", lambda d, m: weekday_in(d, 1, 6)),
    ("周末/这周末/这周内", rf"{THIS}周末{BEFORE}|(?:这个?|本)(?:周|星期){WITHIN}",
     lambda d, m: weekday_in(d, 0, 6)),
    ("下周末", rf"下个?周末{BEFORE}", lambda d, m: weekday_in(d, 1, 6)),
    ("15 号/15 号之前", rf"{NUM}[号日]{CLOCK}",
     lambda d, m: coming_day_of_month(d, to_int(m[1]))),
    ("下个月 15 号", rf"下个?月{NUM}[号日]{CLOCK}",
     lambda d, m: day_in_month(d, to_int(m[1]), 1)),
    ("月底/月底前/这个月内", rf"{THIS}月底{BEFORE}|(?:这个?|本)月{WITHIN}",
     lambda d, m: month_end(d)),
    ("月初/下月初", rf"(?:下个?)?月初{BEFORE}", lambda d, m: day_in_month(d, 5, 1)),
    ("月中", rf"{THIS}月中{BEFORE}", lambda d, m: coming_day_of_month(d, 15)),
    ("下个月（不带日）", rf"下个?月(?:{WITHIN}|底{BEFORE})?", lambda d, m: month_end(d, 1)),
    ("年底/元旦前", rf"年底{BEFORE}|元旦(?:之前|以前|前)", lambda d, m: date(d.year, 12, 31)),
    ("年前/过年前", r"年前|(?:过年|春节)(?:之前|以前|前)",
     lambda d, m: before_spring_festival(d)),
    ("12 月 31 日前", rf"{NUM}(?:月|[./]){NUM}[号日]?{CLOCK}",
     lambda d, m: coming_month_day(d, to_int(m[1]), to_int(m[2]))),
]
RULES = [(row, re.compile(pattern), convert) for row, pattern, convert in RULES]


def resolve_due(due_text: str, day: date) -> tuple[str, date | None]:
    """返回（约定表里的行, 日期）。不在表里或换算不出时日期为 None。"""
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", due_text)).replace("礼拜", "星期")
    text = re.sub(r"星期(?=[一二三四五六日天])", "周", text)
    text = re.sub(r"^(?:最晚|最迟|大概|差不多)", "", text)
    for row, pattern, convert in RULES:
        match = pattern.fullmatch(text)
        if match:
            result = convert(day, match)
            if result is not None:
                return row, result
    return OUT_OF_TABLE, None


# ---------- 校验 ----------

def parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return None


def is_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def key_errors(obj: dict, required: set[str], optional: frozenset[str] = frozenset()) -> list[str]:
    errors = [f"缺少字段 {k}" for k in sorted(required - obj.keys())]
    return errors + [f"多余字段 {k}" for k in sorted(obj.keys() - required - optional)]


class Checker:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.dialogues = self.groups = self.messages = 0
        self.playbooks: Counter[str] = Counter()
        self.apps: Counter[str] = Counter()
        self.acts: Counter[str] = Counter()
        self.due_rows: Counter[str] = Counter()

    def check_file(self, path: Path) -> None:
        def error(text: str) -> None:
            self.errors.append(f"{path.name}：{text}")

        self.dialogues += 1
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return error(f"不是合法的 UTF-8 JSON（{exc}）")
        if not isinstance(data, dict):
            return error("最外层应为对象")

        for text in key_errors(data, DIALOGUE_KEYS):
            error(text)
        if data.get("id") != path.stem:
            error(f"id {data.get('id')!r} 与文件名不一致")
        if data.get("source") not in SOURCES:
            error(f"source 不在枚举里：{data.get('source')!r}")
        if data.get("playbook") not in PLAYBOOKS:
            error(f"playbook 不在枚举里：{data.get('playbook')!r}")
        if data.get("app") not in APPS:
            error(f"app 不在枚举里：{data.get('app')!r}")
        if not is_text(data.get("title")):
            error("title 应为非空文字")
        if not isinstance(data.get("group"), bool):
            error("group 应为 true 或 false")
        self.playbooks[str(data.get("playbook"))] += 1
        self.apps[str(data.get("app"))] += 1
        self.groups += data.get("group") is True

        messages = data.get("messages")
        if not isinstance(messages, list):
            return error("messages 应为数组")
        self.messages += len(messages)
        if not MIN_MESSAGES <= len(messages) <= MAX_MESSAGES:
            error(f"有 {len(messages)} 条消息，应为 {MIN_MESSAGES}–{MAX_MESSAGES} 条")

        previous = None
        for number, message in enumerate(messages, 1):
            where = f"{path.name} 第 {number} 条"
            if not isinstance(message, dict):
                self.errors.append(f"{where}：应为对象")
                continue
            previous = self.check_message(where, message, data.get("group") is True, previous)

        anchor = parse_time(data.get("anchor"))
        if anchor is None:
            error(f"anchor 格式不对：{data.get('anchor')!r}")
        elif previous is not None and anchor < previous:
            error("anchor 早于最后一条消息")

    def check_message(self, where: str, message: dict, group: bool,
                      previous: datetime | None) -> datetime | None:
        """校验一条消息，返回目前为止最晚的消息时间。"""
        def error(text: str) -> None:
            self.errors.append(f"{where}：{text}")

        for text in key_errors(message, MESSAGE_KEYS, frozenset({"promise"})):
            error(text)
        speaker, name, act = message.get("speaker"), message.get("name"), message.get("act")
        if speaker not in SPEAKERS:
            error(f"speaker 不在枚举里：{speaker!r}")
        if group and speaker == "other":
            if not is_text(name):
                error("群聊里对方的消息要写 name")
        elif name is not None:
            error("name 应为 null")
        if not is_text(message.get("text")):
            error("text 应为非空文字")

        time = parse_time(message.get("time"))
        if time is None:
            error(f"time 格式不对：{message.get('time')!r}")
        elif previous is not None and time <= previous:
            error("time 没有晚于上一条")

        if speaker == "system":
            if act is not None:
                error("system 消息的 act 应为 null")
        elif act not in ACTS:
            error(f"act 不在枚举里：{act!r}")
        else:
            self.acts[act] += 1

        promise = message.get("promise")
        if act in ("PROMISE", "PARTIAL"):
            if promise is not None:
                self.check_promise(error, message, promise, time)
            elif act == "PROMISE":
                error("PROMISE 缺少 promise")
            else:
                self.warnings.append(f"{where}：PARTIAL 没有 promise，请确认确实不含兑现内容")
        elif promise is not None:
            error(f"act 为 {act} 时不应有 promise")
        return max(filter(None, (previous, time)), default=None)

    def check_promise(self, error, message: dict, promise: object, time: datetime | None) -> None:
        if not isinstance(promise, dict):
            return error("promise 应为对象")
        for text in key_errors(promise, PROMISE_KEYS):
            error(f"promise {text}")
        if promise.get("by") != message.get("speaker"):
            error("promise.by 与 speaker 不一致")
        if not is_text(promise.get("what")):
            error("promise.what 应为非空文字")
        amount = promise.get("amount")
        if amount is not None and (isinstance(amount, bool) or not isinstance(amount, (int, float))
                                   or amount <= 0):
            error(f"promise.amount 应为正数或 null：{amount!r}")

        due_text, due_date = promise.get("due_text"), promise.get("due_date")
        if due_text is None:
            self.due_rows[NO_DUE_TEXT] += 1
            if due_date is not None:
                error("没有 due_text 却有 due_date")
            return
        if not is_text(due_text):
            return error("due_text 应为非空文字或 null")
        if due_text not in str(message.get("text")):
            error(f"due_text「{due_text}」不是原文的一部分")
        if time is None:
            return
        row, expected = resolve_due(due_text, time.date())
        self.due_rows[row] += 1
        expected_text = expected.isoformat() if expected else None
        if due_date != expected_text:
            error(f"「{due_text}」标注为 {due_date}，按约定应为 {expected_text}（{row}）")

    def print_report(self) -> None:
        def show(title: str, names, counts: Counter[str]) -> None:
            print(f"{title}：" + "，".join(f"{n} {counts[n]}" for n in names))

        for title, items in (("错误", self.errors), ("提醒", self.warnings)):
            if items:
                print(f"{title}（{len(items)}）")
                print("\n".join(f"  {item}" for item in items))
        print(f"段数：{self.dialogues}（群聊 {self.groups}）")
        print(f"消息数：{self.messages}")
        show("playbook", PLAYBOOKS, self.playbooks)
        show("app", APPS, self.apps)
        show("act", ACTS, self.acts)
        print("时间说法（PROMISE 和 PARTIAL 的 due_text）：")
        rows = [row for row, _, _ in RULES]
        for row in rows + [OUT_OF_TABLE, NO_DUE_TEXT]:
            print(f"  {row}：{self.due_rows[row]}")
        rare = [row for row in rows if self.due_rows[row] < 2]
        if rare:
            print(f"出现不足两次的有 {len(rare)} 行：" + "；".join(rare))
        print("结果：" + (f"不通过，{len(self.errors)} 处错误" if self.errors else "通过"))


def main() -> int:
    parser = argparse.ArgumentParser(description="校验评测对话的格式和标注")
    parser.add_argument("directory", nargs="?", type=Path,
                        default=Path(__file__).resolve().parent / "samples")
    directory = parser.parse_args().directory
    files = sorted(directory.glob("*.json"))
    if not files:
        print(f"没有可校验的对话文件：{directory}", file=sys.stderr)
        return 1
    checker = Checker()
    for path in files:
        checker.check_file(path)
    checker.print_report()
    return 1 if checker.errors else 0


if __name__ == "__main__":
    sys.exit(main())
