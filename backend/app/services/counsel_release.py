"""Generate a public preview before the lawyer explicitly approves that exact text."""

import re
import unicodedata

from . import counsel_research
from .counsel import _inspect_structure
from .counsel_facts import REFERENCE
from .evidence_cards import digest

# An edited line must never bypass the check just because it *starts* like a
# generated note. Strip only exact, server-derived metadata; surface all else.
_INTERNAL = re.compile(
    r"LexFlow|内部(?:使用|审阅|核验|附页|提示|备注|草稿|版|稿)|未签发|未经签发|初稿"
    r"|(?:证据|案件|复核)\s*#|(?<![a-z0-9])(?:S|E|A)\d+(?![a-z0-9])"
    r"|支持范围|核查线索|判断边界|技术事实索引|解释版本|分析版本|SHA[- ]?256|[a-f0-9]{32,}"
    r"|本轮(?:未|仅|没有)|未(?:联网)?检索(?:法规|类案)|复核建议|暂未引用技术观测"
    r"|待(?:确[认定]|核[实对验查]|补[充齐]|填[写入]?|复核|签[发署]|定稿|定)|【待|TODO|TBD|_{3,}",
    re.I,
)
_PATH = re.compile(
    r"[/\\∕⁄]|(?:^|\s)[a-z]:|(?:^|[\s:])(?:github\.com|localhost)\b"
    r"|\.(?:zip|tar|gz|rar|7z|py|pyw|js|jsx|ts|tsx|mjs|java|kt|go|rs|cpp|cxx|c|h|hpp|cs|rb"
    r"|swift|vue|php|sql|xml|html|md|yaml|yml|json|txt|pdf|docx?|xlsx?|png|jpg|wav|mp[34])"
    r"(?![a-z0-9])",
    re.I,
)


def _metadata(plan):
    omit = set()
    replace = {}
    for row in plan["records"]:
        prefix = f"证据 #{row['id']} · "
        if row["kind"] != "software":
            omit.add(f"{prefix}{row['cards'][0]['id']}  {row['title']}")
        if row["kind"] == "origin":
            omit.add(f"复核 #{row['review_id']} · 解释版本 {row['version']}")
        for card in row["cards"]:
            omit.add(f"支持范围  {card['support']}")
            omit.add(f"核查线索  {card['support']}")
            replace[f"判断边界  {card['limit']}"] = card["limit"]
            replace[f"{prefix}{card['id']}  {card['observation']}"] = card["observation"]
    return omit, replace


def preview(plan, text, check, template, history_private=()):
    if check["status"] != "PASS":
        return {"ready": False, "blocks": [{"line": 0, "message": "请先处理检查中列出的问题。"}]}
    omit, replace = _metadata(plan)
    citations = counsel_research.public_lines(plan, check)
    private = tuple(counsel_research.private_values(plan, history_private))
    exact = {item["line"] for item in check["findings"] if item["state"] == "exact"}
    evidence = "、".join(f"证据 #{row['id']}" for row in plan["records"]) + "。"
    instructions = {plan["approach"]}
    instructions.update(
        f"{index}. {row['issue']}。{row['action']}" for index, row in enumerate(plan["gaps"], 1)
    )
    output = []
    blocks = []
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        if number in citations:
            line = citations[number]
            if line is None:
                continue
        elif line in omit:
            continue
        if line in replace:
            line = replace[line]
        elif number in exact:
            # Equivalent units and full-width numbers have already been checked.
            ref = REFERENCE.match(unicodedata.normalize("NFKC", line))
            if ref:
                line = ref.string[ref.end() :].strip()
        elif line.startswith(evidence) and line[len(evidence) :].startswith(
            ("各项证据的来源", "具体质证意见")
        ):
            line = line[len(evidence) :]
        value = unicodedata.normalize("NFKC", line)
        if (
            number not in citations
            and private
            and counsel_research.contains_private(value, private)
        ):
            blocks.append({"line": number, "message": "请移除内部意见、人员、版本标记或材料信息。"})
        elif _PATH.search(value):
            blocks.append({"line": number, "message": "请移除文件名、路径、链接或斜杠。"})
        elif _INTERNAL.search(value) or line in instructions:
            blocks.append({"line": number, "message": "请改写内部提示、版本标记或待核内容。"})
        output.append(line)
    if blocks:
        return {"ready": False, "blocks": blocks[:30]}
    public = "\n".join(output)
    projected = _inspect_structure(
        public, template, plan["records"], public=True, has_research=bool(citations)
    )
    if projected["status"] != "PASS":
        return {
            "ready": False,
            "blocks": [
                {"line": 0, "message": "去除内部标记后，" + message}
                for message in projected["actions"]
            ],
        }
    return {
        "ready": True,
        "blocks": [],
        "preview": public,
        "digest": digest(["counsel-external-v1", plan["version"], text, public]),
    }
