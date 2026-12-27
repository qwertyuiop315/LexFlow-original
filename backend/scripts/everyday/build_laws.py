"""从官网网页快照抽取法规条文，生成日常事务知识包的 laws.json。

用法（在 backend 目录下运行）：

    python scripts/everyday/build_laws.py                    离线重建，和仓库里的 laws.json 核对
    python scripts/everyday/build_laws.py --write            离线重建并写入 laws.json
    python scripts/everyday/build_laws.py --fetch civil-code 联网重抓一个来源，只比较条文有没有变
    python scripts/everyday/build_laws.py --fetch civil-code --write
                                                             联网重抓，更新快照、指纹和 laws.json

来源填 all 表示全部重抓。

抽取只删排版用的空白、章节标题和网页页脚，不改条文里的任何一个字和标点。
官网每次返回的网页可能带不同的页面代码，所以重抓时比较的是抽出来的条文，不是网页字节。
有的法律官网上只有修改前的全文和后来的修改决定。这时逐份核对修改决定：用到的条没有被改过，
条号顺延以后正好是现在的条号，才算现行条文。
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / "app" / "data" / "everyday"
ALLOWED_HOSTS = frozenset({"www.gov.cn", "www.court.gov.cn"})
FETCH_INTERVAL_SECONDS = 1.5
MAX_PAGE_BYTES = 8 * 1024 * 1024

LAW_FIELDS = (
    "id",
    "title",
    "issuer",
    "number",
    "kind",
    "effective_from",
    "status",
    "url",
    "sha256",
    "retrieved_at",
    # 条文取自较早的文本时，说明为什么仍然是现行条文。只有这几部法律有这一项。
    "note",
)

BLOCK_TAGS = frozenset(
    # fmt: off
    {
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
    }
    # fmt: on
)
HIDDEN_TAGS = frozenset({"script", "style", "noscript"})

NUMERALS = "零〇一二三四五六七八九十百千"
SPACES = re.compile(r"[\s\u00a0\u2002-\u200b\u202f\u3000\ufeff]+")
# 中文字符和全角标点之间的空白都是排版留下的，去掉；英文和数字之间的空格保留一个。
WIDE = "\u2014\u2018\u2019\u201c\u201d\u2026\u3001-\u303f\u3400-\u9fff\uff00-\uffef"
LAYOUT_SPACE = re.compile(rf"(?<=[{WIDE}]) | (?=[{WIDE}])")
ARTICLE = re.compile(rf"^第([{NUMERALS}]+)条")
# 最高人民法院的「意见」不写「第几条」，每条开头是「（十九）」这样的序号。
ITEM = re.compile(rf"^（([{NUMERALS}]+)）")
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
AMENDING_ITEM = re.compile(rf"^[{NUMERALS}]+、(?:增加|将|删去|删除|把|在)")
AMENDED_ARTICLE = re.compile(rf"(?:作为|改为|将)第([{NUMERALS}]+)条(?:，修改为)?：“(.*)$")
MENTIONED = re.compile(rf"第([{NUMERALS}]+)条")
MOVED = re.compile(rf"第([{NUMERALS}]+)条改为第([{NUMERALS}]+)条")
ADDED = re.compile(rf"作为第([{NUMERALS}]+)条")
REMOVED = re.compile(rf"、(?:删去|删除)第([{NUMERALS}]+)条$")
ADDED_IN_SECTION = re.compile(rf"^“第([{NUMERALS}]+)条")


class ExtractionError(ValueError):
    """快照里找不到要的条文，或者找到的内容不可信。"""


class _TextLines(HTMLParser):
    """把网页变成一段一行的文字；脚本和样式不要。"""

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
    """「一千二百五十九」→ 1259。"""
    digits = {char: index for index, char in enumerate("零一二三四五六七八九")} | {"〇": 0}
    units = {"十": 10, "百": 100, "千": 1000}
    total = current = 0
    for char in numeral:
        if char in digits:
            current = digits[char]
        else:
            total += (current or 1) * units[char]
            current = 0
    return total + current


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


def _walk_articles(
    lines: list[str], start: int, title: str, marker: re.Pattern[str]
) -> dict[int, str]:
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
    if not pairs:
        return {}
    return _walk_articles(lines, min(pairs)[1], title, marker)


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


def _numeral(label: str) -> int:
    match = ARTICLE.fullmatch(label) or ITEM.fullmatch(label)
    if match is None:
        raise ExtractionError(f"条文号写法不对：{label}")
    return number_of(match.group(1))


def extract(raw: bytes, source: dict) -> dict[str, str]:
    """返回 {条文 id: 条文全文}。少一条都算失败。"""
    lines, title = page_lines(raw), source["title"]
    articles = (
        full_text_articles(lines, title)
        or amending_decision_articles(lines)
        or full_text_articles(lines, title, ITEM)
    )
    if not articles:
        raise ExtractionError(f"{source['id']}：网页里没有找到《{title}》的条文")
    texts = {}
    for article in source["articles"]:
        label = article.get("label_in_snapshot", article["label"])
        text = articles.get(_numeral(label))
        if not text:
            raise ExtractionError(f"{article['id']}：网页里没有找到{label}")
        texts[article["id"]] = text
    return texts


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


def amending_changes(raw: bytes, title: str) -> Changes:
    """读修改决定。决定里写明的「第几条改为第几条」用来反过来核对顺延有没有算错。"""
    lines = page_lines(raw)
    if not any(f"修改《{title}》" in line for line in lines):
        raise ExtractionError(f"这一页不是《{title}》的修改决定")
    touched: set[int] = set()
    removed: set[int] = set()
    added: set[int] = set()
    moved: dict[int, int] = {}
    for line in lines:
        if match := ADDED_IN_SECTION.match(line):
            added.add(number_of(match.group(1)))
        if not AMENDING_ITEM.match(line):
            continue
        head = line.split("：“", 1)[0]
        if match := REMOVED.search(head.rstrip("。")):
            removed.add(number_of(match.group(1)))
            continue
        if "增加" in head:
            added.update(number_of(name) for name in ADDED.findall(head))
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


def check_still_current(source: dict, data: Path) -> None:
    """条文取自较早的文本时，用后来的修改决定证明这几条没有变。"""
    changes = [
        amending_changes(read_snapshot(page, data), source["title"])
        for page in source.get("amendments", [])
    ]
    for article in source["articles"]:
        number = _numeral(article.get("label_in_snapshot", article["label"]))
        for change in changes:
            if number in change.touched | change.removed:
                raise ExtractionError(f"{article['id']}：后来的修改决定改过这一条，要换用新的文本")
            number = change.number_after(number)
        if number != _numeral(article["label"]):
            raise ExtractionError(f"{article['id']}：条号顺延以后是第 {number} 条，和登记的不一样")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def dump_json(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def write_text(path: Path, text: str) -> None:
    path.write_bytes(text.encode("utf-8"))


def read_snapshot(page: dict, data: Path = DATA) -> bytes:
    """读出快照并核对指纹；内容被动过就不能用。"""
    raw = gzip.decompress((data / "snapshots" / page["snapshot"]).read_bytes())
    if len(raw) != page["bytes"] or hashlib.sha256(raw).hexdigest() != page["sha256"]:
        raise ExtractionError(f"{page['snapshot']}：快照和 sources.json 里登记的指纹对不上")
    return raw


def pack_snapshot(raw: bytes) -> bytes:
    """同样的网页总是压成同样的字节，方便看版本差异。"""
    buffer = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buffer, compresslevel=9, mtime=0) as file:
        file.write(raw)
    return buffer.getvalue()


def build(sources: dict, data: Path = DATA) -> dict:
    """只用本地快照生成 laws.json 的内容，不联网。"""
    laws, articles = [], []
    for source in sources["sources"]:
        laws.append({field: source[field] for field in LAW_FIELDS if field in source})
        texts = extract(read_snapshot(source, data), source)
        check_still_current(source, data)
        articles += [
            {
                "id": article["id"],
                "law": source["id"],
                "label": article["label"],
                "text": texts[article["id"]],
                "plain": article["plain"],
            }
            for article in source["articles"]
        ]
    return {
        "version": sources["checked_at"].replace("-", "."),
        "checked_at": sources["checked_at"],
        "review_after_days": sources["review_after_days"],
        "laws": laws,
        "articles": articles,
    }


def _check_url(url: str) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS:
        raise ExtractionError(f"只抓取官方网站 {'、'.join(sorted(ALLOWED_HOSTS))}，不访问：{url}")


class _SameSiteRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str) -> bytes:
    _check_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    opener = urllib.request.build_opener(_SameSiteRedirects)
    with opener.open(request, timeout=60) as response:
        raw = response.read(MAX_PAGE_BYTES + 1)
    if len(raw) > MAX_PAGE_BYTES:
        raise ExtractionError(f"网页太大，不像法规页面：{url}")
    return raw


def pages_of(source: dict) -> list[dict]:
    """一个来源用到的全部网页：条文所在的页，加上后来的修改决定。"""
    return [source, *source.get("amendments", [])]


def _content(raw: bytes, page: dict, source: dict) -> dict:
    """网页里真正要用的内容，重抓时拿来比较。"""
    if page is source:
        return extract(raw, source)
    changes = amending_changes(raw, source["title"])
    return {page["title"]: f"改动 {sorted(changes.touched | changes.removed | changes.added)}"}


def refetch(sources: dict, wanted: list[str], *, write: bool, data: Path = DATA) -> bool:
    """联网重抓指定来源，报告每一条有没有变。返回是否全都没变。"""
    by_id = {source["id"]: source for source in sources["sources"]}
    names = list(by_id) if wanted == ["all"] else wanted
    unknown = [name for name in names if name not in by_id]
    if unknown:
        raise ExtractionError(f"sources.json 里没有这个来源：{'、'.join(unknown)}")
    same = True
    for name in names:
        source = by_id[name]
        for page in pages_of(source):
            raw = download(page["url"])
            time.sleep(FETCH_INTERVAL_SECONDS)
            fresh = _content(raw, page, source)
            saved = _content(read_snapshot(page, data), page, source)
            changed = [key for key, text in fresh.items() if text != saved[key]]
            same = same and not changed
            print(f"{name}（{page['title']}）：核对 {len(fresh)} 项，{len(changed)} 项有变化")
            for key in changed:
                print(f"  {key}\n    原来：{saved[key]}\n    现在：{fresh[key]}")
            if write:
                _save_page(raw, page, sources, data)
    if write:
        write_text(data / "sources.json", dump_json(sources))
    return same


def _save_page(raw: bytes, page: dict, sources: dict, data: Path) -> None:
    (data / "snapshots" / page["snapshot"]).write_bytes(pack_snapshot(raw))
    # 一页上登记了几部法规时，它们共用一个快照文件，要一起更新。
    for source in sources["sources"]:
        for other in pages_of(source):
            if other["snapshot"] == page["snapshot"]:
                other["sha256"] = hashlib.sha256(raw).hexdigest()
                other["bytes"] = len(raw)
                other["retrieved_at"] = date.today().isoformat()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成并核对日常事务知识包的法规条文")
    parser.add_argument(
        "--fetch", nargs="+", metavar="来源", help="联网重抓这些来源（填 id 或 all）"
    )
    parser.add_argument("--write", action="store_true", help="把结果写进仓库；不加只核对")
    options = parser.parse_args(argv)
    sources = read_json(DATA / "sources.json")
    try:
        unchanged = refetch(sources, options.fetch, write=options.write) if options.fetch else True
        built = dump_json(build(sources))
    except ExtractionError as error:
        print(error, file=sys.stderr)
        return 1
    target = DATA / "laws.json"
    if options.write:
        write_text(target, built)
        print(f"已写入 {target}")
        return 0
    current = target.read_text(encoding="utf-8") if target.exists() else ""
    if current != built:
        print("laws.json 和快照重建的结果不一致，请运行 build_laws.py --write", file=sys.stderr)
        return 1
    count = len(json.loads(built)["articles"])
    print(f"laws.json 和 {len(sources['sources'])} 个官网快照一致，共 {count} 条")
    return 0 if unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
