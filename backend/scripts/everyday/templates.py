"""文稿模板：和手机端用同一种写法填，检查缺了哪个值都读得通。"""

from __future__ import annotations

import re
from collections.abc import Mapping

from scripts.everyday.pack import Pack

VARIABLES = {
    "me": "小林",
    "contact": "平台私信",
    "my_address": "学苑路 5 号",
    "today": "2026 年 12 月 14 日",
    "deadline_date": "2026 年 12 月 21 日",
    "other": "发布者",
    "subject": "",
    "positions": "",
    "evidence_list": "",
    "law_list": "",
    "finding": "写明是 AI 生成（文件里的标识写着“人工智能生成”）",
    "findings": "1. 文件里的标识写着“人工智能生成”（不能判断是谁发布的）\n2. 画面右下角有“AI 生成”字样（不能判断是谁加上去的）",
    "quotes": "1. 「把钱先转过来」\n2. 「别告诉别人」",
}
FACT_SAMPLES = {
    "text": "平台显示的名称",
    "money": "3200 元",
    "date": "2026 年 12 月 4 日",
    "link": "https://example.cn/1",
}
# 程序写稿时一定会给的，对方称呼没填就用剧本里的默认称呼；其他的都可能缺。
ALWAYS_GIVEN = {"today", "deadline_date", "other", "subject"}
TAG = re.compile(r"\{\{([#^/]?)\s*([a-z_]+)\s*\}\}")
MESSAGE_LIMIT = 200
# 手机应用会去掉模板里汉字和数字之间的空格，但去不掉紧贴在段落标记里侧的。
LOOSE_SPACE = re.compile(r"\{\{[#^]\w+\}\} +| +\{\{/\w+\}\}")
# 缺了某个值以后容易留下的痕迹：花括号、叠在一起的标点、空引号、行首的标点、连着的空格。
LEFTOVERS = re.compile(
    r"[{}]|[，、；：][，、；：。！？]|[。！？][，、；：。]|“”|‘’|「」|（）|《》"
    r"|(?:^|\n)[，、；：。）”]|  "
)
PAIRS = ("“”", "‘’", "「」", "（）", "《》", "【】")
# 写进文书的鉴别结果，要说明只是手机上的初步检查。
MODEST = "初查"


class TemplateError(ValueError):
    """模板的段落没有写完整。"""


def render(template: str, values: Mapping[str, str | None]) -> str:
    """填模板。写法和手机端一致：空白的值当作没有，多余的空行合成一行。"""
    known = {name: value for name, value in values.items() if value and value.strip()}
    return re.sub(r"\n{3,}", "\n\n", _render(template, known)).strip()


def _render(source: str, values: Mapping[str, str]) -> str:
    pieces, at = [], 0
    while tag := TAG.search(source, at):
        pieces.append(source[at : tag.start()])
        mark, name = tag.groups()
        at = tag.end()
        if mark == "/":
            raise TemplateError(f"多了一个结束标记 {name}")
        if not mark:
            pieces.append(values.get(name, ""))
            continue
        close = "{{/" + name + "}}"
        end = source.find(close, at)
        if end < 0:
            raise TemplateError(f"{name} 段落没有结束")
        if (mark == "#") == (name in values):
            pieces.append(_render(source[at:end], values))
        at = end + len(close)
    return "".join(pieces) + source[at:]


def _numbered(lines: list[str]) -> str:
    return "\n".join(f"{index}. {line}" for index, line in enumerate(lines, 1))


def sample_values(pack: Pack, book: dict) -> dict[str, str]:
    """试填用的内容。人名和地点都是编的，要求、材料和依据取自剧本本身。"""
    titles = {law["id"]: law["title"] for law in pack.laws["laws"]}
    cites = {a["id"]: f"《{titles[a['law']]}》{a['label']}" for a in pack.laws["articles"]}
    positions = [item for item in book["positions"] if item["requires"]] or book["positions"][:1]
    laws = list(dict.fromkeys(law for item in positions for law in item["laws"]))
    facts = {fact["id"]: FACT_SAMPLES[fact["kind"]] for fact in book["facts"]}
    return (
        VARIABLES
        | facts
        | {
            "other": book["counterparty"],
            "subject": book["subject"],
            "positions": _numbered([item["title"] for item in positions]),
            "evidence_list": _numbered([item["evidence"][0]["title"] for item in book["elements"]]),
            "law_list": _numbered([cites[law] for law in laws if law in cites]),
        }
    )


def text_problems(text: str) -> list[str]:
    found = [
        f"没写干净「{text[max(0, m.start() - 6) : m.end() + 6]!r}」"
        for m in LEFTOVERS.finditer(text)
    ]
    return found + [f"{a}{b} 不成对" for a, b in PAIRS if text.count(a) != text.count(b)]


def check_templates(pack: Pack) -> list[str]:
    return [
        f"{book['id']}/{draft['id']}/{tone}：{problem}"
        for book in pack.playbooks
        for draft in book["drafts"]
        for tone, template in draft["tones"].items()
        for problem in _template_problems(template, draft["form"], sample_values(pack, book))
    ]


def _template_problems(template: str, form: str, values: dict[str, str]) -> list[str]:
    names = {name for _, name in TAG.findall(template)}
    found = [f"没有约定的变量 {name}" for name in sorted(names - values.keys())]
    found += [f"「{m.group().strip()}」里侧多了空格" for m in LOOSE_SPACE.finditer(template)]
    if names & {"finding", "findings"} and MODEST not in template:
        found.append(f"写了鉴别结果，却没有说明只是手机{MODEST}")
    # 什么都有、什么都没填、每次只缺一个，三种情况都要读得通。
    cases = {"": values, "什么都没填时": {name: values[name] for name in ALWAYS_GIVEN}}
    cases |= {f"没有 {name} 时": values | {name: ""} for name in sorted(names - ALWAYS_GIVEN)}
    for case, given in cases.items():
        try:
            text = render(template, given)
        except TemplateError as error:
            return [*found, str(error)]
        found += [f"{case}{problem}" for problem in text_problems(text)]
        if form == "message" and len(text) > MESSAGE_LIMIT:
            found.append(f"{case}有 {len(text)} 个字，超过 {MESSAGE_LIMIT}")
    return found
