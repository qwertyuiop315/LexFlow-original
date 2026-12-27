"""把官网网页变成一行一段的文字。只去掉排版空白，不改字和标点。"""

from __future__ import annotations

import re
from html.parser import HTMLParser

BLOCK_TAGS = frozenset(
    [
        "address",
        "article",
        "blockquote",
        "body",
        "br",
        "center",
        "dd",
        "div",
        "dl",
        "dt",
        "footer",
        "form",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "tbody",
        "td",
        "th",
        "thead",
        "title",
        "tr",
        "ul",
    ]
)
HIDDEN_TAGS = frozenset({"script", "style", "noscript"})

SPACES = re.compile(r"[\s\u00a0\u2002-\u200b\u202f\u3000\ufeff]+")
# 中文字符和全角标点之间的空白都是排版留下的，去掉；英文和数字之间的空格保留一个。
WIDE = "\u2014\u2018\u2019\u201c\u201d\u2026\u3001-\u303f\u3400-\u9fff\uff00-\uffef"
LAYOUT_SPACE = re.compile(rf"(?<=[{WIDE}]) | (?=[{WIDE}])")

NUMERALS = "零〇一二三四五六七八九十百千"
DIGITS = {char: index for index, char in enumerate("零一二三四五六七八九")} | {"〇": 0}
UNITS = {"十": 10, "百": 100, "千": 1000}


class _TextLines(HTMLParser):
    """每个块级标签都换行；脚本和样式不要。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._pieces: list[str] = []
        self._hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in HIDDEN_TAGS:
            self._hidden += 1
        elif tag in BLOCK_TAGS:
            self._pieces.append("\0")

    def handle_endtag(self, tag: str) -> None:
        if tag in HIDDEN_TAGS:
            self._hidden = max(0, self._hidden - 1)
        elif tag in BLOCK_TAGS:
            self._pieces.append("\0")

    def handle_data(self, data: str) -> None:
        if not self._hidden:
            self._pieces.append(data)

    def lines(self) -> list[str]:
        lines = (clean(part) for part in "".join(self._pieces).split("\0"))
        return [line for line in lines if line]


def clean(text: str) -> str:
    """去掉排版空白：全角空格、不换行空格、源码换行都算。"""
    return LAYOUT_SPACE.sub("", SPACES.sub(" ", text)).strip()


def decode(raw: bytes) -> str:
    declared = re.search(rb"charset=[\"']?([\w-]+)", raw[:4096])
    encoding = declared.group(1).decode("ascii").lower() if declared else "utf-8"
    return raw.decode("gb18030" if encoding in {"gb2312", "gbk"} else encoding)


def page_lines(raw: bytes) -> list[str]:
    parser = _TextLines()
    parser.feed(decode(raw))
    parser.close()
    return parser.lines()


def number_of(numeral: str) -> int:
    """「一千二百五十九」→ 1259，「12」→ 12。"""
    if numeral.isdigit():
        return int(numeral)
    total = current = 0
    for char in numeral:
        if char in DIGITS:
            current = DIGITS[char]
        else:
            total += (current or 1) * UNITS[char]
            current = 0
    return total + current
