"""从官网网页里抽出条文。

官网上的条文有五种排法：整部法规、修改决定里引号中的新条文、
司法文件的「（十九）」和「2.」两种条目，以及附在别的文件后面、带罪名的刑法条文。
"""

from __future__ import annotations

import re

from scripts.everyday.pages import NUMERALS, number_of, page_lines

ARTICLE = re.compile(rf"^第([{NUMERALS}]+)条")
# 最高人民法院的「意见」不写「第几条」，每条开头是「（十九）」或者「2.」。
ITEM = re.compile(rf"^（([{NUMERALS}]+)）")
NUMBERED = re.compile(r"^(\d{1,3})\.")
MARKERS = (ARTICLE, ITEM, NUMBERED)
# 附在文件后面的刑法条文：「第二百六十六条【诈骗罪】诈骗公私财物……」。罪名是编者加的，不是条文。
ATTACHED = re.compile(rf"^(第[{NUMERALS}]+条(?:之[{NUMERALS}]+)?)【[^】]+】")
ATTACHMENT = re.compile(r"^【附件\d*】$")

HEADING = re.compile(rf"^第[{NUMERALS}]+(?:分编|编|章|节)")
# 司法解释用「一、管辖」这样的小标题分节，标题不带句末标点。
SECTION = re.compile(rf"^[{NUMERALS}]+、[^。；：]{{1,60}}$")
# 「（2017年1月6日……公布 根据……修订）」这类附注不属于任何一条。
AMENDMENT_NOTE = re.compile(r"^（\d{4}年\d{1,2}月\d{1,2}日.*(?:通过|公布|修正|修订|施行).*）$")
FOOTER = re.compile(
    r"^(?:责任编辑|【我要纠错】|扫一扫|相关稿件|相关链接|新闻链接|链接[:：]?$|国家规章库|解读$"
    r"|最高人民法院$|中国共产党新闻网|分享到|\[?打印|关闭窗口|附件?[:：]|附录)"
)
# 修改决定的写法：「九、将第一百六十二条改为第一百六十五条，修改为：“……”」
AMENDING_ITEM = re.compile(rf"^(?:[{NUMERALS}]+、|（[{NUMERALS}]+）)(?:增加|将|删去|删除|把|在|第)")
AMENDED_ARTICLE = re.compile(rf"(?:作为|改为|将)第([{NUMERALS}]+)条(?:，修改为)?：“(.*)$")


class ExtractionError(ValueError):
    """快照里找不到要的条文，或者找到的内容不可信。"""


def _title_positions(lines: list[str], title: str) -> list[int]:
    """标题有时拆成两三行，有时字与字之间加了空格，去掉空格连起来比较。"""
    wanted = title.replace(" ", "")
    found = []
    for start in range(len(lines)):
        joined = ""
        for line in lines[start : start + 4]:
            joined += line.replace(" ", "")
            if joined == wanted:
                found.append(start)
                break
            if not wanted.startswith(joined):
                break
    return found


def _is_layout(line: str) -> bool:
    """章节标题和修改附注不属于任何一条，不能混进上一条的末尾。"""
    return bool(
        HEADING.match(line)
        or SECTION.match(line)
        or AMENDMENT_NOTE.match(line)
        or line.replace(" ", "") == "附则"
    )


def _walk(lines: list[str], start: int, title: str, marker: re.Pattern[str]) -> dict[int, str]:
    """从「第一条」往下走，只认序号刚好加一的条，正文里提到别的条不会被当成新的一条。"""
    ends = set(_title_positions(lines, title))
    articles: dict[int, list[str]] = {}
    current = 0
    for index in range(start, len(lines)):
        line = lines[index]
        match = marker.match(line)
        number = number_of(match.group(1)) if match else None
        if match and number == current + 1:
            current += 1
            rest = line[match.end() :].strip()
            articles[current] = [rest] if rest else []
        elif index in ends or FOOTER.match(line) or (number == 1 and current > 1):
            break
        elif not _is_layout(line):
            articles[current].append(line)
    return {number: "\n".join(paragraphs) for number, paragraphs in articles.items()}


def full_text_articles(
    lines: list[str], title: str, marker: re.Pattern[str] = ARTICLE
) -> dict[int, str]:
    """整部法规的网页。一页上有几部法规时，取离标题最近的那个「第一条」。"""
    matches = ((index, marker.match(line)) for index, line in enumerate(lines))
    starts = [index for index, match in matches if match and number_of(match.group(1)) == 1]
    pairs = []
    for position in _title_positions(lines, title):
        following = [start for start in starts if start > position]
        if following:
            pairs.append((following[0] - position, following[0]))
    return _walk(lines, min(pairs)[1], title, marker) if pairs else {}


def amending_decision_articles(lines: list[str]) -> dict[int, str]:
    """修改决定的网页：条文写在引号里，每段开头都有一个左引号，只有末段有右引号。"""
    articles: dict[int, str] = {}
    index = 0
    while index < len(lines):
        match = AMENDED_ARTICLE.search(lines[index])
        if not (match and AMENDING_ITEM.match(lines[index])):
            index += 1
            continue
        paragraphs = [match.group(2)]
        while not paragraphs[-1].endswith("”"):
            index += 1
            if index >= len(lines) or not lines[index].startswith("“"):
                raise ExtractionError(f"修改决定里第{match.group(1)}条的引号没有收尾")
            paragraphs.append(lines[index][1:])
        paragraphs[-1] = paragraphs[-1][:-1]
        articles[number_of(match.group(1))] = "\n".join(paragraphs)
        index += 1
    return articles


def attached_articles(lines: list[str]) -> dict[str, str]:
    """附在别的文件后面的刑法条文，按完整条号查，因为有「第二百五十三条之一」。"""
    articles: dict[str, list[str]] = {}
    label = None
    for line in lines:
        if match := ATTACHED.match(line):
            label = match.group(1)
            articles[label] = [line[match.end() :].strip()]
        elif ATTACHMENT.match(line) or FOOTER.match(line):
            label = None
        elif label:
            articles[label].append(line)
    return {label: "\n".join(paragraphs) for label, paragraphs in articles.items()}


def numeral(label: str) -> int:
    for marker in MARKERS:
        if match := marker.fullmatch(label):
            return number_of(match.group(1))
    raise ExtractionError(f"条文号写法不对：{label}")


def extract(raw: bytes, source: dict) -> dict[str, str]:
    """返回 {条文 id: 条文全文}。少一条都算失败。"""
    lines, title = page_lines(raw), source["title"]
    numbered = (
        full_text_articles(lines, title)
        or amending_decision_articles(lines)
        or full_text_articles(lines, title, ITEM)
        or full_text_articles(lines, title, NUMBERED)
    )
    attached = {} if numbered else attached_articles(lines)
    if not (numbered or attached):
        raise ExtractionError(f"{source['id']}：网页里没有找到《{title}》的条文")
    texts = {}
    for article in source["articles"]:
        label = article.get("label_in_snapshot", article["label"])
        text = attached.get(label) or numbered.get(numeral(label) if numbered else 0)
        if not text:
            raise ExtractionError(f"{article['id']}：网页里没有找到{label}")
        texts[article["id"]] = text
    return texts
