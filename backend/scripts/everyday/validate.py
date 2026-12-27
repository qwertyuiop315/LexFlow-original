"""检查日常事务知识包有没有写错。每次改动以后、发布以前运行。

用法（在 backend 目录下运行，不联网）：

    python scripts/everyday/validate.py

检查这些：

- 每个文件符合 schema/ 里的约定，laws.json 和用官网快照重新生成的一样；
- 引用的条文、渠道、文稿、办法、事实、问题都存在，登记了的条文、渠道、文稿都真的用到；
- 文稿模板写法正确，缺了哪个值都读得通，短消息不超长；
- 打分规则写法正确，几种常见处境各有说得通、而且互不相同的首选办法；
- 期限写了「重新起算」的，引用的条文里确实这么规定；
- 没有个人信息、威胁人的话、包赢的话、没解释的行话，也没有手写的条号和网址；
- 界面上的引号统一写「」，说到对方时不用「他」「她」。

有问题就逐条列出，并以非零状态退出。太久没有重新核对官网的，只提醒，不算问题。
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.everyday.build_laws import DATA, ExtractionError, build, pages_of, read_json

PLAYBOOK_IDS = ("rent-deposit", "wage", "refund", "prepaid-card", "loan", "other")


@dataclass(frozen=True)
class Pack:
    sources: dict
    laws: dict
    channels: dict
    playbooks: list[dict]

    @classmethod
    def load(cls, data: Path = DATA) -> Pack:
        return cls(
            read_json(data / "sources.json"),
            read_json(data / "laws.json"),
            read_json(data / "channels.json"),
            [read_json(data / "playbooks" / f"{name}.json") for name in PLAYBOOK_IDS],
        )


# ---- JSON Schema ----
# 项目没有装 jsonschema，这里只实现 schema/ 里用到的关键字；遇到不认识的直接报错，不会漏查。

JSON_TYPES = {"object": dict, "array": list, "string": str, "null": type(None)}
NUMBERS = {"integer": int, "number": (int, float)}
# 关键字：（适用的类型，怎样算符合，不符合时怎么说）
KEYWORDS: dict[str, tuple[Any, Any, str]] = {
    "enum": (object, lambda value, allowed: value in allowed, "只能是 {0} 之一"),
    "const": (object, lambda value, only: value == only, "只能是 {0}"),
    "pattern": (str, lambda value, regex: re.search(regex, value, re.ASCII), "写法不符合 {0}"),
    "minLength": (str, lambda value, least: len(value) >= least, "太短，至少 {0} 个字"),
    "maxLength": (str, lambda value, most: len(value) <= most, "太长，最多 {0} 个字"),
    "minItems": (list, lambda value, least: len(value) >= least, "太少，至少 {0} 项"),
    "maxItems": (list, lambda value, most: len(value) <= most, "太多，最多 {0} 项"),
    "uniqueItems": (
        list,
        lambda value, _: len(set(map(json.dumps, value))) == len(value),
        "有重复",
    ),
    "minimum": ((int, float), lambda value, least: value >= least, "不能小于 {0}"),
    "maximum": ((int, float), lambda value, most: value <= most, "不能大于 {0}"),
    "minProperties": (dict, lambda value, least: len(value) >= least, "至少写 {0} 项"),
}
STRUCTURE = {"$ref", "type", "required", "properties", "additionalProperties", "items", "oneOf"}
ANNOTATIONS = {"$schema", "$defs", "title", "description"}


class SchemaError(ValueError):
    """schema 本身用了这里不支持的关键字。"""


def _is_type(value: Any, name: str) -> bool:
    if name in NUMBERS:
        return isinstance(value, NUMBERS[name]) and not isinstance(value, bool)
    return isinstance(value, JSON_TYPES[name])


def _name(item: Any, index: int) -> str:
    """报错时用 id 指明是哪一项，比第几项好找。"""
    return str(item.get("id", index)) if isinstance(item, dict) else str(index)


def schema_problems(value: Any, schema: dict, path: str, root: dict | None = None) -> list[str]:
    root = root or schema
    if unknown := schema.keys() - KEYWORDS.keys() - STRUCTURE - ANNOTATIONS:
        raise SchemaError(f"schema 里有不支持的关键字：{sorted(unknown)}")
    found: list[str] = []
    if "$ref" in schema:
        target = root["$defs"][schema["$ref"].removeprefix("#/$defs/")]
        found += schema_problems(value, target, path, root)
    if "oneOf" in schema:
        branches = [schema_problems(value, branch, path, root) for branch in schema["oneOf"]]
        if sum(not branch for branch in branches) != 1:
            found += min(branches, key=len) or [f"{path}：同时符合几种写法，分不清是哪一种"]
    kinds = schema.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(_is_type(value, kind) for kind in kinds):
        return [*found, f"{path}：类型应当是 {'、'.join(kinds)}"]
    for keyword, (applies, fits, message) in KEYWORDS.items():
        if keyword in schema and isinstance(value, applies) and not fits(value, schema[keyword]):
            found.append(f"{path}：{message.format(schema[keyword])}")
    if isinstance(value, dict):
        fields = schema.get("properties", {})
        found += [
            f"{path}：缺少 {name}" for name in schema.get("required", []) if name not in value
        ]
        for name, item in value.items():
            if name in fields:
                found += schema_problems(item, fields[name], f"{path}/{name}", root)
            elif schema.get("additionalProperties") is False:
                found.append(f"{path}：多了没有约定的 {name}")
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            found += schema_problems(item, schema["items"], f"{path}/{_name(item, index)}", root)
    return found


def check_schema(pack: Pack, data: Path) -> list[str]:
    found = []
    for name in ("sources", "laws", "channels"):
        schema = read_json(data / "schema" / f"{name}.schema.json")
        found += schema_problems(getattr(pack, name), schema, name)
    schema = read_json(data / "schema" / "playbook.schema.json")
    for expected, book in zip(PLAYBOOK_IDS, pack.playbooks, strict=True):
        found += schema_problems(book, schema, expected)
        if book.get("id") != expected:
            found.append(f"{expected}：文件名和里面的 id 不一致")
    return found


# ---- 来源和条文 ----


def check_sources(pack: Pack, data: Path) -> list[str]:
    """条文必须能从快照重新生成；登记的日期要说得通；快照不多也不少。"""
    found = []
    try:
        if build(pack.sources, data) != pack.laws:
            found.append("laws.json 和用快照重新生成的不一致，请运行 build_laws.py --write")
    except (ExtractionError, OSError) as error:
        found.append(f"条文不能从快照重新生成：{error}")
    checked_at, listed = pack.sources["checked_at"], set()
    for source in pack.sources["sources"]:
        pages = pages_of(source)
        listed |= {page["snapshot"] for page in pages}
        for page in pages:
            if page["effective_from"] > checked_at:
                found.append(f"{source['id']}：{page['title']}在核对那天还没有施行")
            if page["retrieved_at"] > checked_at:
                found.append(f"{source['id']}：抓取日期晚于核对日期")
        if any(source["effective_from"] < page["effective_from"] for page in pages):
            found.append(f"{source['id']}：施行日期没有跟着最近一次修改更新")
    stray = {path.name for path in (data / "snapshots").iterdir()} ^ listed
    return found + [f"snapshots/{name}：清单和目录对不上" for name in sorted(stray)]


# ---- 引用 ----


def _duplicates(ids: list[str], where: str) -> list[str]:
    return [f"{where}：{name} 出现了不止一次" for name, times in Counter(ids).items() if times > 1]


def _missing(wanted: list[str], known: set[str], where: str) -> list[str]:
    return [f"{where}：引用了不存在的 {name}" for name in wanted if name not in known]


def _ids(items: list[dict]) -> list[str]:
    return [item["id"] for item in items]


def laws_used(book: dict) -> list[str]:
    parts = (book["elements"], book["positions"], book["options"], book["time_limits"])
    return [law for part in parts for item in part for law in item["laws"]]


def check_references(pack: Pack) -> list[str]:
    articles, channels = _ids(pack.laws["articles"]), _ids(pack.channels["channels"])
    found = _duplicates(articles, "laws.json") + _duplicates(channels, "channels.json")
    found += _duplicates(_ids(pack.laws["laws"]), "laws.json")
    used_laws: set[str] = set()
    used_channels: set[str] = set()
    for book in pack.playbooks:
        name, options, drafts = book["id"], book["options"], _ids(book["drafts"])
        for part in ("questions", "elements", "positions", "options", "time_limits", "drafts"):
            found += _duplicates(_ids(book[part]), f"{name}/{part}")
        for question in book["questions"]:
            found += _duplicates(_ids(question["options"]), f"{name}/{question['id']}")
        for element in book["elements"]:
            found += _duplicates(_ids(element["evidence"]), f"{name}/{element['id']}")
        slots = [slot for element in book["elements"] for slot in element["evidence"]]
        if sum(slot.get("holds_promise", False) for slot in slots) != 1:
            found.append(f"{name}：要正好写明一格放对方答应的那段聊天")
        found += _duplicates([reply["act"] for reply in book["replies"]], f"{name}/replies")
        used_laws |= set(laws_used(book))
        used_channels |= {option["channel"] for option in options}
        found += _missing(laws_used(book), set(articles), name)
        found += _missing([o["channel"] for o in options if o["channel"]], set(channels), name)
        found += _missing([o["draft"] for o in options if o["draft"]], set(drafts), name)
        found += _missing([r["suggest"] for r in book["replies"]], set(_ids(options)), name)
        for position in book["positions"]:
            where = f"{name}/{position['id']}"
            found += _missing(position["requires"], set(_ids(book["elements"])), where)
        unused = set(drafts) - {option["draft"] for option in options}
        found += [f"{name}：文稿 {draft} 没有办法用到" for draft in sorted(unused)]
        replied = {reply["act"] for reply in book["replies"]}
        needed = {"PROMISE", "DELAY", "REFUSE", "PARTIAL", "DENY"}
        found += [f"{name}：没有说对方 {act} 时怎么办" for act in sorted(needed - replied)]
    found += [f"{law}：没有剧本用到这一条" for law in articles if law not in used_laws]
    found += [f"{item}：没有剧本用到这个渠道" for item in channels if item not in used_channels]
    return found


# ---- 认出是哪类事 ----

CONFIDENT = 3


def suggest(playbooks: list[dict], text: str) -> str:
    """按关键词猜是哪类事，和安卓端一样：得分太低就归到「其他」，得分相同取前面的。"""
    scores = {
        book["id"]: sum(word["weight"] for word in book["keywords"] if word["text"] in text)
        for book in playbooks
    }
    best = max(scores, key=lambda name: scores[name])
    return best if scores[best] >= CONFIDENT else "other"


def check_keywords(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        words = [word["text"] for word in book["keywords"]]
        found += _duplicates(words, f"{book['id']}/keywords")
        for example in book["promise_examples"]:
            if (guess := suggest(pack.playbooks, example)) != book["id"]:
                found.append(f"{book['id']}：例句「{example}」会被认成 {guess}")
    return found


# ---- 文稿模板 ----

VARIABLES = (
    "me",
    "other",
    "subject",
    "amount",
    "due_date",
    "promise_quote",
    "promise_date",
    "today",
    "deadline_date",
    "address",
    "my_address",
    "positions",
    "evidence_list",
    "law_list",
    "contact",
)
# 这两个日期由程序给出，写稿时一定有；其他的都可能缺。
ALWAYS_GIVEN = {"today", "deadline_date"}
TAG = re.compile(r"\{\{([#^/]?)\s*([a-z_]+)\s*\}\}")
MESSAGE_LIMIT = 200
# 手机应用会去掉模板里汉字和数字之间的空格，但去不掉紧贴在段落标记里侧的。
LOOSE_SPACE = re.compile(r"\{\{[#^]\w+\}\} +| +\{\{/\w+\}\}")
# 缺了某个值以后容易留下的痕迹：花括号、叠在一起的标点、空引号、行首的标点、连着的空格。
LEFTOVERS = re.compile(
    r"[{}]|[，、；：][，、；：。！？]|[。！？][，、；：。]|“”|‘’|（）|《》|(?:^|\n)[，、；：。）”]|  "
)
PAIRS = ("“”", "‘’", "（）", "《》", "【】")


class TemplateError(ValueError):
    """模板的段落没有写完整。"""


def render(template: str, values: Mapping[str, str | None]) -> str:
    """填模板。写法和安卓端一致：空白的值当作没有，多余的空行合成一行。"""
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
    return {
        "me": "小林",
        "other": "老周",
        "subject": book["subject"],
        "amount": "2800 元",
        "due_date": "2026 年 12 月 4 日",
        "promise_quote": "你放心，月初那几天我一定给你办好",
        "promise_date": "2026 年 12 月 1 日",
        "today": "2026 年 12 月 14 日",
        "deadline_date": "2026 年 12 月 21 日",
        "address": "幸福路小区 3 栋",
        "my_address": "学苑路 5 号",
        "positions": _numbered([item["title"] for item in positions]),
        "evidence_list": _numbered([item["evidence"][0]["title"] for item in book["elements"]]),
        "law_list": _numbered([cites[law] for law in laws if law in cites]),
        "contact": "聊天里直接回我",
    }


def text_problems(text: str) -> list[str]:
    found = [
        f"没写干净「{text[max(0, m.start() - 6) : m.end() + 6]!r}」"
        for m in LEFTOVERS.finditer(text)
    ]
    return found + [f"{a}{b} 不成对" for a, b in PAIRS if text.count(a) != text.count(b)]


def check_templates(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        values = sample_values(pack, book)
        written = [text for draft in book["drafts"] for text in draft["tones"].values()]
        if bool(book["place"]) != any("{{address}}" in text for text in written):
            found.append(f"{book['id']}/place：文书里写到地点的才要说明是什么地方，两边要对上")
        for draft in book["drafts"]:
            for tone, template in draft["tones"].items():
                where = f"{book['id']}/{draft['id']}/{tone}"
                names = {name for _, name in TAG.findall(template)}
                found += [
                    f"{where}：没有约定的变量 {name}" for name in sorted(names - {*VARIABLES})
                ]
                found += [
                    f"{where}：「{m.group().strip()}」里侧多了空格"
                    for m in LOOSE_SPACE.finditer(template)
                ]
                # 什么都有、什么都没填、每次只缺一个，三种情况都要读得通。
                cases = {"": values}
                cases["什么都没填时"] = {name: values[name] for name in ALWAYS_GIVEN}
                for name in sorted(names - ALWAYS_GIVEN):
                    cases[f"没有 {name} 时"] = values | {name: ""}
                for case, given in cases.items():
                    try:
                        text = render(template, given)
                    except TemplateError as error:
                        found.append(f"{where}：{error}")
                        break
                    found += [f"{where}：{case}{problem}" for problem in text_problems(text)]
                    if draft["form"] == "message" and len(text) > MESSAGE_LIMIT:
                        found.append(f"{where}：{case}有 {len(text)} 个字，超过 {MESSAGE_LIMIT}")
    return found


# ---- 打分规则 ----


@dataclass(frozen=True)
class Situation:
    """一件事眼下的情况。None 表示不知道，和它有关的条件一律不算成立。"""

    overdue_days: int | None = None
    replies: tuple[str, ...] = ()
    silent_days: int | None = None
    evidence_ready: float = 1.0
    missing_elements: frozenset[str] = frozenset()
    answers: Mapping[str, str] = field(default_factory=dict)
    amount: float | None = None
    tried: frozenset[str] = frozenset()
    days_to_limit: Mapping[str, int] = field(default_factory=dict)


def _holds(condition: str, wanted: Any, now: Situation) -> bool:
    match condition:
        case "overdue_days_gte":
            return now.overdue_days is not None and now.overdue_days >= wanted
        case "overdue_days_lt":
            return now.overdue_days is not None and now.overdue_days < wanted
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


@dataclass(frozen=True)
class Ranked:
    option: dict
    score: int
    reasons: list[dict]


def rank(book: dict, now: Situation) -> list[Ranked]:
    """给办法排序：把成立的规则加起来，分数相同先用轻的、快的。"""
    ranked = []
    for option in book["options"]:
        rules = [
            rule
            for rule in option["fit"]
            if all(_holds(name, wanted, now) for name, wanted in rule["when"].items())
        ]
        ranked.append(Ranked(option, sum(rule["score"] for rule in rules), rules))
    return sorted(ranked, key=lambda r: (-r.score, r.option["stage"], r.option["wait_days"]))


# 没有特别说明的情况：过期十天、两千多元、证据比较齐、已经提醒过一次。
USUAL = Situation(overdue_days=10, amount=2800, evidence_ready=0.8, tried=frozenset({"remind"}))
TYPICAL = {
    "刚到期": replace(USUAL, overdue_days=1, tried=frozenset()),
    "被拖了两次": replace(USUAL, replies=("DELAY", "DELAY")),
    "被拒绝": replace(USUAL, replies=("REFUSE",)),
    "联系不上": replace(USUAL, silent_days=5),
    "证据不足": replace(USUAL, evidence_ready=0.3),
    "金额很小": replace(USUAL, amount=60),
    "期限快到": replace(USUAL, days_to_limit={"limitation": 20, "arbitration": 20}),
}


def _condition_problems(book: dict, when: dict) -> list[str]:
    options, limits = _ids(book["options"]), _ids(book["time_limits"])
    answers = {question["id"]: _ids(question["options"]) for question in book["questions"]}
    found = []
    for condition, wanted in when.items():
        if condition in {"tried", "not_tried"} and wanted not in options:
            found.append(f"没有 {wanted} 这个办法")
        if condition == "element_missing" and wanted not in _ids(book["elements"]):
            found.append(f"没有 {wanted} 这个事实")
        if condition == "days_to_limit_lt" and wanted["limit"] not in limits:
            found.append(f"没有 {wanted['limit']} 这个期限")
        if condition == "answer" and wanted["is"] not in answers.get(wanted["question"], []):
            found.append(f"问题 {wanted['question']} 没有 {wanted['is']} 这个选项")
    return found


def check_rules(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        for option in book["options"]:
            where, rules = f"{book['id']}/{option['id']}/fit", option["fit"]
            for rule in rules:
                found += [f"{where}：{text}" for text in _condition_problems(book, rule["when"])]
            scores = [rule["score"] for rule in rules]
            if 0 in scores:
                found.append(f"{where}：分数是 0 的规则没有意义")
            # 两种理由都要有，才说得清什么时候合适、什么时候不合适。
            if not (max(scores) > 0 > min(scores)):
                found.append(f"{where}：要同时写合适和不合适的情况")
            if not any(r["when"] == {"tried": option["id"]} and r["score"] < 0 for r in rules):
                found.append(f"{where}：没有写已经办过以后要减分，会反复推荐同一个办法")
            conditions = [json.dumps(rule["when"], sort_keys=True) for rule in rules]
            found += _duplicates(conditions, where)
    return found


def check_typical(pack: Pack) -> list[str]:
    """处境变了，首选的办法也要跟着变，而且要说得出理由。"""
    found = []
    for book in pack.playbooks:
        first = {name: rank(book, now)[0] for name, now in TYPICAL.items()}
        for name, best in first.items():
            if best.score <= 0:
                found.append(f"{book['id']}：「{name}」时没有一个办法合适")
        chosen = [best.option["id"] for best in first.values()]
        found += _duplicates(chosen, f"{book['id']} 几种常见处境的首选办法")
    return found


# ---- 期限 ----

# 催过、对方答应过，期限重新算的依据；对方付过一部分的依据写在另一条里。
RESTART_BASIS = {
    "demand": {"civil-195", "arbrules-27"},
    "agree": {"civil-195", "arbrules-27"},
    "pay_part": {"limitation-14"},
}


def check_limits(pack: Pack) -> list[str]:
    found = []
    for book in pack.playbooks:
        for limit in book["time_limits"]:
            where, laws = f"{book['id']}/{limit['id']}", set(limit["laws"])
            if not (limit["years"] or limit["months"] or limit["days"]):
                found.append(f"{where}：没有写期限多长")
            for restart in limit["restarts_on"]:
                if not laws & RESTART_BASIS[restart]:
                    found.append(f"{where}：{restart} 会重新起算，但没有引用这样规定的条文")
            if "civil-188" in laws and not limit["restarts_on"]:
                found.append(f"{where}：三年期限可以重新起算，不能写成空的")
    return found


# ---- 措辞 ----

PRIVATE = {
    "手机号": re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"),
    "座机号": re.compile(r"(?<!\d)0\d{2,3}[- ]\d{7,8}(?!\d)"),
    "身份证号": re.compile(r"(?<!\d)\d{17}[\dXx](?![\dXx])"),
    "银行卡号": re.compile(r"(?<!\d)\d{16,19}(?!\d)"),
    "邮箱": re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),
}
HOTLINE = re.compile(r"(?<!\d)1\d{4}(?!\d)")
HAND_WRITTEN = {
    "条号": re.compile(r"第[零一二三四五六七八九十百千0-9]+条"),
    "网址": re.compile(r"https?://|www\.|\.(?:cn|com)\b"),
}
PROMISES = re.compile(
    r"(?<!不)(?:一定|肯定|必定|保证)(?:能|会|可以)?(?:赢|胜诉|要回|拿回)|[包稳]赢|必胜"
)
JARGON = re.compile(
    r"请求权|举证责任|诉讼时效|中断|抗辩|标的|给付|债权人|债务人|质证|连带责任|格式条款|主体资格"
    r"|诉求|合意|一审终审|裁定|判令|不可抗力|情势变更|管辖"
)
# 和安卓端发出前的检查一致：模板自己不能写出会被拦下的话。
THREATS = re.compile(
    r"弄死|打断|砍(?:了|死|你)|找人(?:收拾|弄|堵|打)|(?:上门|去你家)[^，。]{0,4}(?:闹|堵)|等着瞧|不得好死"
    r"|(?:不给|不退|不还|否则|不然)[^。！？\n]{0,16}(?:曝光|网上|朋友圈|抖音|微博|告诉你(?:家人|单位|老板|同事))"
    r"|人肉|骗子|傻[逼子瓜]|垃圾|不要脸|畜生|王八|去死|滚"
)
GENDERED = re.compile(r"(?<!其)[他她](?!人)")
CURLY = re.compile(r"[“”‘’]")
# 这些字段是网址和指纹，不是写给人看的话。
NOT_PROSE = {"url", "source_url", "snapshot", "sha256", "id"}


def _texts(value: Any, path: str) -> Iterator[tuple[str, str]]:
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for name, item in value.items():
            if name not in NOT_PROSE:
                yield from _texts(item, f"{path}/{name}")
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _texts(item, f"{path}/{_name(item, index)}")


def check_wording(pack: Pack) -> list[str]:
    found = []
    everything = {"sources": pack.sources, "laws": pack.laws, "channels": pack.channels}
    everything |= {book["id"]: book for book in pack.playbooks}
    for name, content in everything.items():
        for path, text in _texts(content, name):
            found += [f"{path}：像是{kind}" for kind, rule in PRIVATE.items() if rule.search(text)]
    hotlines = {channel["phone"] for channel in pack.channels["channels"]}
    for book in pack.playbooks:
        for path, text in _texts(book, book["id"]):
            unknown = set(HOTLINE.findall(text)) - hotlines
            found += [f"{path}：渠道里没有 {number} 这个电话" for number in sorted(unknown)]
            for kind, rule in HAND_WRITTEN.items():
                if rule.search(text):
                    found.append(f"{path}：不要手写{kind}，引用 laws 或 channel 才能核对")
            for rule, reason in ((PROMISES, "说得太满"), (JARGON, "是没解释的行话")):
                found += [f"{path}：「{word}」{reason}" for word in sorted(set(rule.findall(text)))]
            if GENDERED.search(text):
                found.append(f"{path}：不知道对方的性别，写「对方」")
            # 写给别人的稿子用通行的“”，界面上的话用「」。
            if "/tones/" not in path and CURLY.search(text):
                found.append(f"{path}：界面上的引号写「」")
        for draft in book["drafts"]:
            for tone, text in draft["tones"].items():
                if match := THREATS.search(text):
                    where = f"{book['id']}/{draft['id']}/{tone}"
                    found.append(f"{where}：「{match.group()}」像在威胁或者骂人")
    return found


def problems(data: Path = DATA) -> list[str]:
    """查出全部问题。结构都不对时先报结构，后面的检查没有意义。"""
    pack = Pack.load(data)
    if found := check_schema(pack, data):
        return found
    found = check_sources(pack, data)
    checks = (
        check_references,
        check_keywords,
        check_templates,
        check_rules,
        check_limits,
        check_wording,
    )
    for check in checks:
        found += check(pack)
    # 引用断了就排不了序，先把前面的改好。
    return found or check_typical(pack)


def main() -> int:
    found = problems()
    for problem in found:
        print(problem)
    if found:
        print(f"\n共 {len(found)} 处问题。")
        return 1
    pack = Pack.load()
    options = sum(len(book["options"]) for book in pack.playbooks)
    print(
        f"没有发现问题：{len(pack.laws['laws'])} 部法规 {len(pack.laws['articles'])} 条，"
        f"{len(pack.channels['channels'])} 个渠道，{len(pack.playbooks)} 个剧本 {options} 个办法。"
    )
    age = (date.today() - date.fromisoformat(pack.sources["checked_at"])).days
    if age > pack.sources["review_after_days"]:
        print(f"提醒：上次核对官网是 {age} 天前，该运行 build_laws.py --fetch all 重新核对了。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
