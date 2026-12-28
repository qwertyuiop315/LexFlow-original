"""找出稿子里不许改动的东西：占位符、金额、日期、期限和法条。

润色回来的稿子和原稿各找一遍，多一个少一个都能看出来。宁可多抓：抓多了，
顶多让模型重写一次；抓漏了，用户就可能把改错的金额发出去。
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache

from ..outbound_guard import PLACEHOLDER
from .knowledge import files

_CN = "零〇一二两三四五六七八九十百千万"
_WEEK = "(?:周|星期|礼拜)"
# 单独一个「一」多半不是数量，如「哪一天」；后面跟着「内、前、后」才是期限。
_COUNT = rf"(?:\d+(?:\.\d+)?|半|(?!一个?[天日周月年](?!之?以?[内前后]))[{_CN}]+)"

# 排在前面的先认，免得「两百天」被拆成金额「两百」。
_FACT = re.compile(
    "|".join(
        [
            rf"第[{_CN}\d]+[条款项](?:之[{_CN}]+)?",
            rf"[上下本这]*个?{_WEEK}[一二三四五六日天末]",
            rf"[上下本这]个?(?:{_WEEK}|月[初中底末]?)",
            r"[年月][初中底末]|[今明后前去]年",
            r"大?[今明后昨前]天|[今明昨][日晚早]",
            rf"(?:午|晚上?|早上?)[{_CN}]+点半?",
            rf"{_COUNT}(?:%|年|日|天|个?月|个?(?:{_WEEK}|小时|工作日))",
            rf"百分之[{_CN}\d]+",
            r"\d+(?:\.\d+)?[万千百wk]?",
            # 「两千八」不带单位也是钱；「千万别忘了」开头不是数，不算。
            rf"[一二两三四五六七八九十][{_CN}]*[百千万][{_CN}]*",
            rf"(?!一块)[{_CN}]+(?=元|块)",
        ]
    ),
    re.IGNORECASE,
)
_FULL_NAME = "中华人民共和国"


def differences(before: str, after: str) -> list[str]:
    """改稿比原稿少了什么、多了什么；都没动就是空的。"""
    old, new = _facts(before), _facts(after)
    return [f"少了{item}" for item in sorted(old - new)] + [
        f"多了{item}" for item in sorted(new - old)
    ]


def _facts(text: str) -> set[str]:
    plain = _tidy(PLACEHOLDER.sub(" ", text))
    return {*PLACEHOLDER.findall(text), *_laws(plain), *_FACT.findall(plain)}


def _tidy(text: str) -> str:
    """同一个意思的不同写法先统一：「2,800 元」和「2800元」，「2026-12-04」和「2026年12月4日」。"""
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"(?m)^\s*\d{1,2}[.、)](?!\d)", "", text)  # 列表的序号不是内容
    text = re.sub(r"[ \t]+", "", text)
    text = re.sub(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", r"\1年\2月\3日", text)
    text = re.sub(r"(?<![\d.])0+(?=\d)", "", text)
    text = re.sub(rf"(?<=[\d{_CN}])号", "日", text)
    # 「到今天还没收到」说的是现在，不是约好的日子。
    return re.sub(r"[到至]今[天日]?(?![晚早年])", "", text)


def _laws(text: str) -> set[str]:
    """书名号里的，加上没写书名号但法规库里有的。全称和简称算同一部。"""
    text = text.replace(_FULL_NAME, "")
    return {*re.findall(r"《([^《》]+)》", text), *(name for name in _law_names() if name in text)}


@lru_cache
def _law_names() -> list[str]:
    laws = json.loads(files()["laws.json"])["laws"]
    return [law["title"].replace(_FULL_NAME, "") for law in laws]
