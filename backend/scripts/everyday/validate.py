"""检查手机知识包有没有写错。每次改动以后、发布以前运行。

用法（在 backend 目录下运行，不联网）：

    python scripts/everyday/validate.py

检查这些：

- 每个文件符合 schema/ 里的约定，laws.json 和用官网快照重新生成的一样；
- 案例的观点逐字来自官网快照，案情里的数字在原页上找得到；
- 引用的条文、案例、渠道、文稿、办法、事实、问题都存在，登记了的都真的用到；
- 每个剧本对五种鉴别结论都说清了作用，没看出 AI 痕迹时不能说成「是真的」；
- 文稿模板写法正确，缺了哪个值都读得通，短消息不超长，写到鉴别结果时说明是初查；
- 打分规则写法正确，每种处境都推得出办法，照着办不会绕圈；
- 期限写了「重新起算」的，引用的条文里确实这么规定；
- 没有个人信息、威胁人的话、包赢的话、没解释的行话，也没有手写的条号和网址。

有问题就逐条列出，并以非零状态退出。太久没有重新核对官网的，只提醒，不算问题。
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from scripts.everyday.build_laws import DATA, ExtractionError, build, pages_of, read_json
from scripts.everyday.json_schema import schema_problems
from scripts.everyday.pack import Pack
from scripts.everyday.precedents import check_cases
from scripts.everyday.rules import (
    STANCES,
    VERDICTS,
    check_limits,
    check_rules,
    check_walks,
    duplicates,
    ids,
)
from scripts.everyday.templates import check_templates
from scripts.everyday.wording import check_wording

# 不立事的剧本：只解释结果，不要求备材料、写稿、应对回复。
GENERAL = "general"


def check_schema(pack: Pack, data: Path) -> list[str]:
    found = []
    for name in ("sources", "laws", "channels", "cases", "index"):
        schema = read_json(data / "schema" / f"{name}.schema.json")
        found += schema_problems(getattr(pack, name), schema, name)
    schema = read_json(data / "schema" / "playbook.schema.json")
    for expected, book in zip(pack.index["playbooks"], pack.playbooks, strict=True):
        found += schema_problems(book, schema, expected)
        if book.get("id") != expected:
            found.append(f"{expected}：文件名和里面的 id 不一致")
    return found


def check_sources(pack: Pack, data: Path) -> list[str]:
    """条文必须能从快照重新生成；登记的日期要说得通；快照不多也不少。"""
    found = []
    try:
        if build(pack.sources, data) != pack.laws:
            found.append("laws.json 和用快照重新生成的不一致，请运行 build_laws.py --write")
    except (ExtractionError, OSError) as error:
        found.append(f"条文不能从快照重新生成：{error}")
    checked_at = pack.sources["checked_at"]
    listed = {case["snapshot"] for case in pack.cases["cases"]}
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


def _missing(wanted: list[str], known: set[str], where: str) -> list[str]:
    return [f"{where}：引用了不存在的 {name}" for name in wanted if name not in known]


def laws_used(book: dict) -> list[str]:
    parts = ("nature", "roles", "elements", "positions", "options", "time_limits")
    drafts = [law for draft in book["drafts"] for law in draft.get("laws", ())]
    return [law for part in parts for item in book[part] for law in item["laws"]] + drafts


def check_references(pack: Pack) -> list[str]:
    known = {
        "条文": ids(pack.laws["articles"]),
        "渠道": ids(pack.channels["channels"]),
        "案例": ids(pack.cases["cases"]),
    }
    used: dict[str, set[str]] = {name: set() for name in known}
    found = duplicates(ids(pack.laws["laws"]), "laws.json")
    found += duplicates(
        [asked for article in pack.laws["articles"] for asked in article["asked"]], "常见问法"
    )
    for name, items in known.items():
        found += duplicates(items, name)
    if pack.index["general"] not in pack.index["playbooks"]:
        found.append("index：general 要指向一个存在的剧本")
    for book in pack.playbooks:
        wanted = {
            "条文": laws_used(book),
            "渠道": [option["channel"] for option in book["options"] if "channel" in option],
            "案例": book["cases"],
        }
        for name, items in wanted.items():
            used[name] |= set(items)
            found += _missing(items, set(known[name]), book["id"])
        found += _inner_references(book)
    for name, items in known.items():
        found += [f"{item}：没有剧本用到这个{name}" for item in items if item not in used[name]]
    return found


def _inner_references(book: dict) -> list[str]:
    """剧本内部的引用：文稿、办法、要说清的事。"""
    name, options, drafts = book["id"], ids(book["options"]), ids(book["drafts"])
    found = []
    for part in ("facts", "questions", "elements", "positions", "options", "time_limits", "drafts"):
        found += duplicates(ids(book[part]), f"{name}/{part}")
    for question in book["questions"]:
        found += duplicates(ids(question["options"]), f"{name}/{question['id']}")
    for element in book["elements"]:
        found += duplicates(ids(element["evidence"]), f"{name}/{element['id']}")
    used = [option["draft"] for option in book["options"] if "draft" in option]
    found += _missing(used, set(drafts), name)
    found += [f"{name}：文稿 {draft} 没有办法用到" for draft in drafts if draft not in used]
    found += _missing([r["suggest"] for r in book["replies"] if "suggest" in r], {*options}, name)
    for position in book["positions"]:
        where = f"{name}/{position['id']}"
        found += _missing(position["requires"], set(ids(book["elements"])), where)
    return found


def check_coverage(pack: Pack) -> list[str]:
    """该说的都说到：五种结论、对方的八种态度、收鉴别结果的格子、交给电脑复核。"""
    found = []
    for book in pack.playbooks:
        name = book["id"]
        told = [verdict for role in book["roles"] for verdict in role["verdicts"]]
        found += duplicates(told, f"{name}/roles")
        found += [f"{name}：没有说「{v}」起什么作用" for v in VERDICTS if v not in told]
        for role in book["roles"]:
            if "nothing" in role["verdicts"] and "不等于" not in role["text"]:
                found.append(f"{name}：没看出 AI 痕迹不等于是真的，要写明")
        if name == GENERAL:
            continue
        acts = [reply["act"] for reply in book["replies"]]
        found += duplicates(acts, f"{name}/replies")
        found += [f"{name}：没有说对方 {act} 时怎么办" for act in STANCES if act not in acts]
        slots = [slot for element in book["elements"] for slot in element["evidence"]]
        kinds = [slot["kinds"] for slot in slots if "finding" in slot["kinds"]]
        if not kinds:
            found.append(f"{name}：没有放鉴别结果的格子")
        if any(kind != ["finding"] for kind in kinds):
            found.append(f"{name}：放鉴别结果的格子不能再收别的材料")
        if not any(option["action"] == "review" for option in book["options"]):
            found.append(f"{name}：没有「交给律师工作台深度复核」这个办法")
    return found


def problems(data: Path = DATA) -> list[str]:
    """查出全部问题。结构都不对时先报结构，后面的检查没有意义。"""
    pack = Pack.load(data)
    if found := check_schema(pack, data):
        return found
    found = check_sources(pack, data) + check_cases(pack.cases, data)
    checks = (
        check_references,
        check_coverage,
        check_templates,
        check_rules,
        check_limits,
        check_wording,
    )
    for check in checks:
        found += check(pack)
    # 引用断了就排不了序，先把前面的改好。
    return found or check_walks(pack)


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
        f"{len(pack.cases['cases'])} 个案例，{len(pack.channels['channels'])} 个渠道，"
        f"{len(pack.playbooks)} 个剧本 {options} 个办法。"
    )
    age = (date.today() - date.fromisoformat(pack.sources["checked_at"])).days
    if age > pack.sources["review_after_days"]:
        print(f"提醒：上次核对官网是 {age} 天前，该运行 build_laws.py --fetch all 重新核对了。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
