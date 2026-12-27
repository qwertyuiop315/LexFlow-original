"""条文取自较早的文本时，用后来的修改决定证明用到的条没有变。"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from scripts.everyday.articles import AMENDING_ITEM, ExtractionError, numeral
from scripts.everyday.pages import NUMERALS, number_of, page_lines

MENTIONED = re.compile(rf"第([{NUMERALS}]+)条")
MOVED = re.compile(rf"第([{NUMERALS}]+)条改为第([{NUMERALS}]+)条")
ADDED = re.compile(rf"作为第([{NUMERALS}]+)条")
REMOVED = re.compile(rf"[、）](?:删去|删除)第([{NUMERALS}]+)条$")
ADDED_IN_SECTION = re.compile(rf"^“第([{NUMERALS}]+)条")
# 一份决定改好几部法律时，每部各占一节：「四、对《中华人民共和国广告法》作出修改」
LAW_SECTION = re.compile(rf"^[{NUMERALS}]+、对《([^》]+)》作出修改$")


@dataclass(frozen=True)
class Changes:
    """一份修改决定动了哪些条。没有提到的条内容不变，只会因为前面增删而顺延。"""

    touched: frozenset[int]
    removed: frozenset[int]
    added: frozenset[int]

    def number_after(self, number: int) -> int:
        """原来的第几条，修改以后是第几条。"""
        number -= sum(1 for gone in self.removed if gone < number)
        for inserted in sorted(self.added):
            if inserted <= number:
                number += 1
        return number


def _lines_about(lines: list[str], title: str) -> list[str]:
    """这份决定里讲这部法律的那一部分。"""
    heads = [
        (index, match.group(1))
        for index, line in enumerate(lines)
        if (match := LAW_SECTION.match(line))
    ]
    if heads:
        ends = [index for index, _ in heads[1:]] + [len(lines)]
        for (start, name), end in zip(heads, ends, strict=True):
            if name == title:
                return lines[start + 1 : end]
    elif any(f"修改《{title}》" in line for line in lines):
        return lines
    raise ExtractionError(f"这一页不是《{title}》的修改决定")


def amending_changes(raw: bytes, title: str) -> Changes:
    """读修改决定。决定里写明的「第几条改为第几条」用来反过来核对顺延有没有算错。"""
    touched: set[int] = set()
    removed: set[int] = set()
    added: set[int] = set()
    moved: dict[int, int] = {}
    for line in _lines_about(page_lines(raw), title):
        if match := ADDED_IN_SECTION.match(line):
            added.add(number_of(match.group(1)))
        if not AMENDING_ITEM.match(line):
            continue
        head = line.split("：“", 1)[0]
        if match := REMOVED.search(head.rstrip("。")):
            removed.add(number_of(match.group(1)))
            continue
        if inserted := ADDED.findall(head):
            added.update(number_of(name) for name in inserted)
            continue
        renamed = {number_of(old): number_of(new) for old, new in MOVED.findall(head)}
        moved |= renamed
        touched |= {number_of(name) for name in MENTIONED.findall(head)} - set(renamed.values())
    changes = Changes(frozenset(touched), frozenset(removed), frozenset(added))
    if not (touched or removed or added):
        raise ExtractionError(f"没有读出《{title}》的修改决定改了哪些条")
    wrong = [old for old, new in moved.items() if changes.number_after(old) != new]
    if wrong:
        raise ExtractionError(f"《{title}》修改决定的条号顺延算不对：第 {wrong} 条")
    return changes


def check_still_current(source: dict, read: Callable[[dict], bytes]) -> None:
    """用到的条被改过就报错；条号顺延以后和登记的对不上也报错。[read] 按登记信息读出快照。"""
    changes = [
        amending_changes(read(page), source["title"]) for page in source.get("amendments", [])
    ]
    for article in source["articles"]:
        if not changes and "label_in_snapshot" not in article:
            continue
        number = numeral(article.get("label_in_snapshot", article["label"]))
        for change in changes:
            if number in change.touched | change.removed:
                raise ExtractionError(f"{article['id']}：后来的修改决定改过这一条，要换用新的文本")
            number = change.number_after(number)
        if number != numeral(article["label"]):
            raise ExtractionError(f"{article['id']}：条号顺延以后是第 {number} 条，和登记的不一样")
