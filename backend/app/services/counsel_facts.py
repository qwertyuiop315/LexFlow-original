"""Local verification for rendered software observations, never a legal judgment.

Compare the displayed values accepted by the reviewer, not hidden unrounded
floats. Only whole, controlled observations can be marked as matching. A
free-form rewrite is left for the lawyer even if all its numbers look right.
"""

import re
import unicodedata
from decimal import Decimal

# The labels follow software_comparison.evidence_base and the P0/P7 cards.
# No guessed numeric values for "不适用" or ratios with unknown denominators.
LABELS = {
    "S1": ("指纹相似度", "共同词元指纹", "上游指纹", "剩余指纹"),
    "S2": ("完全相同的文件内容",),
    "S3": ("统一函数结构 IR 相似度", "剩余对应"),
    "S4": ("直接调用关系相似度", "剩余对应"),
    "S5": ("跨文件模块依赖相似度", "剩余对应"),
    "S6": ("指纹覆盖率", "指纹覆盖率"),
    "S11": ("控制流相似度", "剩余结构"),
    "S12": ("定义与使用关系相似度", "剩余结构"),
    "S22": ("逻辑候选", "单一数值差异"),
    "S24": ("共同窗口", "排除上游", "排除重复", "排除低多样性", "待核实现"),
    "S25": ("近似对应", "保留词元", "保留词元"),
    "S26": ("共同源码", "上游扣除", "保留待核"),
    "S27": ("已定位对应区间", "匹配词元"),
    "S28": ("已复核版本", "已定位对应区间"),
}
REFERENCE = re.compile(r"证据\s*#\s*(\d+)(?:\s*·\s*([a-zA-Z]+\d+))?")
NUMBER = re.compile(
    r"(?P<value>[-+]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))"
    r"[ \t]*(?P<unit>个百分点|%|‰|种|段|项|条|对|组|个|行|次|元|秒|份|处|倍)?"
)
SIDE = re.compile(r"(?<![A-Za-z])([AB])(?:\s*侧)?\s*(?:为|有|[:：])?\s*$")
TECHNICAL = re.compile(
    r"相似度|指纹覆盖率|近似对应|保留词元|共同词元指纹|逻辑候选|共同窗口|共同源码|上游扣除|保留待核"
    r"|对应区间|匹配词元|匹配区间|匹配了?\s*\d+\s*个词元|已复核版本"
)
# Triage a conclusion on the line after a citation too. It cannot be verified
# by matching the previous line's numbers. These cues never decide liability.
INFERENCE = re.compile(
    r"(?<!不)(?<!未)(?<!不能)(?<!无法)(?<!不得)(?<!并非)(?<!难以)"
    r"(?:足以|直接|已经|据此|必然|无疑|可以|能够|由此|只可能|必定)"
    r"[^。！？\n]{0,14}(?:抄袭|复制|侵权|权属|在先|原创|接触|同源|胜诉)"
    r"|(?:抄袭|复制|侵权|权属|接触|同源)(?:事实)?(?:已经|已)?(?:成立|确定|坐实|无疑)"
    r"|(?:全仓|整个仓库|所有函数|全部源码)[^。！？\n]{0,12}(?:相同|一致|匹配|对应|复制)"
)
# Match the subject even if two unrelated cards happen to have the same value.
SUBJECT = {
    "S1": "指纹相似度",
    "S3": "统一函数结构",
    "S4": "直接调用关系",
    "S5": "跨文件模块依赖",
    "S6": "指纹覆盖率",
    "S11": "控制流",
    "S12": "定义与使用关系",
    "S22": "逻辑候选",
    "S24": "共同窗口",
    "S25": "近似对应",
    "S26": "共同源码",
    "S27": "对应区间",
    "S28": "已复核版本",
}

# History counts do not encode provenance, completeness or the direction of a
# transfer. Screen separate lines as well as the edited citation itself.
_HISTORY_CLAIM = re.compile(
    r"已复核版本|复核了?[零〇一二两三四五六七八九十百千万\d]+(?:个|份)?版本"
    r"|(?:版本|片段|区间|函数|提交|源码|仓库|代码)(?:的)?覆盖(?:率|度|了)"
    r"|(?:全(?:部|部版本|仓)?|完整|完全|百分之百|100(?:\.0+)?%)覆盖"
    r"|覆盖(?:率|全部|所有|完整)|(?:版本|材料|历史|记录)(?:已)?(?:完整|无遗漏|无缺口|连续)"
    r"|(?:上游|共同来源|独立开发)(?:已经|已)?(?:扣除|排除|确定|证实)|(?:排除|扣除)了?(?:上游|共同来源)"
    r"|(?:首次|最早|最初|最先)(?:可见|出现|发表|提交|创作|发布|完成|编写|开发|版本)"
    r"|(?:创作|完成|开发|编写|发布|提交)(?:日期|时间|在先|于)|(?:始于|早于|先于|晚于)"
    r"|(?:复制方向|权属|著作权|作者|权利归属)(?:已经|已)?(?:为|归|是|确定|明确|属于|系|由|在|[:：])"
    r"|(?:片段|程序|版本|源码|代码|函数|实现)(?:均|全部)?(?:来自|源于)"
    r"|(?:复制自|转抄自|抄袭自|复制了|抄袭了)|(?:复制|抄袭)(?:其|该|[AB甲乙丙对])"
    r"|(?:证明|表明|认定|说明|确定|确认|证实|可见|推定|推断|故|系|即)[^。！？]{0,14}"
    r"(?:谁先|复制|抄袭|在先|创造|创作|权属|所有权|著作权|原创|同源|首次|作者|侵权)"
    r"|(?:支持|反向|相反)(?:材料|证据|本争点)|(?:该|此|本)(?:项|条|份)?(?:记录|材料|证据|演变|片段|版本)"
    r"(?:可|足以|可以|能够|仅|直接|已)?(?:支持|反驳|推翻|证明|证实)"
)


def history_scope(payload, selected):
    """Bind a public, non-identifying qualification to the reviewed selection."""
    report = payload["repository_history"]
    issue = selected.get("issue")
    direction = issue["direction"] if issue else "unlinked"
    roles = {
        "supports": "本项列为关联争点的支持材料。",
        "refutes": "本项列为关联争点的反向材料，不能用作该争点的支持材料。",
        "unlinked": "本项未关联具体争点。",
    }
    if direction not in roles:
        raise ValueError("争点关联方向尚未确认")
    scope = roles[direction] + "仅涉及人工选定并复核的版本及区间。"
    if report["gap"]:
        scope += "现有历史记录存在缺口，无法确认版本连续性。"
    if report["upstream"]:
        scope += "材料涉及上游来源，需另行核实共同来源的影响。"
    if not report.get("upstream_complete"):
        scope += "上游材料缺失或不完整，不能排除共同来源。"
    scope += "区间对应不能证明全覆盖、复制方向、创作时间或权利归属。"
    return {
        "direction": direction,
        "issue_id": issue["id"] if issue else None,
        "issue_title": issue["title"] if issue else "",
        "gap": report["gap"],
        "upstream": report["upstream"],
        "scope": scope,
    }


def source_metadata(report):
    """Only expose the first representative pair, never file bodies or previews."""
    locations = {}
    alignment = report.get("professional", {}).get("expression", {}).get("alignment", {})
    for key, pairs in (("S1", report.get("pairs")), ("S25", alignment.get("pairs"))):
        if not pairs:
            continue
        pair = pairs[0]
        locations[key] = []
        for i, (side, field) in enumerate((("A", "left"), ("B", "right"))):
            path, line = pair[field][:2]
            locations[key].append(
                {
                    "side": side,
                    "path": path,
                    "start": line,
                    "end": pair["ends"][i] if pair.get("ends") else line,
                    "file_hash": pair["sha256"][i] if pair.get("sha256") else None,
                    "snapshot_hash": report["profiles"][i]["sha256"],
                }
            )
    rows = report.get("attribution", {}).get("regions", [])
    if rows:
        row = next((r for r in rows if r["excluded"]), rows[0])
        locations["S26"] = [
            {
                "side": side,
                "path": loc["path"],
                "start": loc["start"],
                "end": loc["end"],
                "file_hash": loc["sha256"],
                "snapshot_hash": report["profiles"][index]["sha256"],
            }
            for index, (side, loc) in enumerate(
                zip(("A", "B", "U"), [row["left"], row["right"], *row["sources"][:1]], strict=False)
            )
        ]
    return locations


def _normalized(text):
    return unicodedata.normalize("NFKC", text)


def _read(text):
    """Retain original precision, units and A/B binding; never sort measurements."""
    previous_end = 0
    for match in NUMBER.finditer(text):
        side = SIDE.search(text, previous_end, match.start())
        yield {
            "value": match["value"],
            "unit": match["unit"] or "",
            "side": side[1] if side else "",
        }
        previous_end = match.end()


def _metric(card, index, reading):
    labels = LABELS[card]
    name = labels[index] if index < len(labels) else "其他观测"
    denominator = ""
    if reading["unit"] == "%":
        denominator = {
            "S1": "扣除共同上游后的不同指纹并集",
            "S6": f"{reading['side']} 侧扣除共同上游后的不同指纹数",
        }.get(card, "扣除共同上游后的对应结构并集")
    return {**reading, "name": name, "denominator": denominator}


def catalogue(records, case_id=None):
    facts = []
    for row in records:
        if row.get("kind") != "software":
            continue
        for card in row["cards"]:
            key = card["id"]
            if key not in LABELS:
                continue
            observation = card["observation"]
            readings = list(_read(_normalized(observation)))
            # When S1 etc. has no applicable percentage, every subsequent
            # numeric observation shifts one slot, not just the first one.
            offset = int(
                bool(readings) and LABELS[key][0].endswith("相似度") and readings[0]["unit"] != "%"
            )
            metrics = [_metric(key, i + offset, item) for i, item in enumerate(readings)]
            if not metrics:
                continue
            facts.append(
                {
                    "key": f"{row['id']}:{key}",
                    "case_id": case_id,
                    "evidence_id": row["id"],
                    "card_id": key,
                    "review_id": row.get("review_id"),
                    "version": row.get("version"),
                    "result_hash": row.get("result_hash"),
                    "observation": observation,
                    "support": card.get("support", ""),
                    "limit": card.get("limit", ""),
                    "metrics": metrics,
                    "locations": row.get("locations", {}).get(key, []),
                    **({"history_evidence": row["history_evidence"]} if key == "S28" else {}),
                }
            )
    return facts


def quote(fact):
    text = f"证据 #{fact['evidence_id']} · {fact['card_id']}  {fact['observation']}"
    if fact["card_id"] == "S28":
        text += "\n" + fact["history_evidence"]["scope"]
    return text


def _equivalent(original, edited):
    if original["side"] != edited["side"]:
        return False
    raw = edited["value"]
    if len(raw) > 32 or raw.startswith("-"):
        return False
    expected = Decimal(original["value"])
    value = Decimal(raw)
    if original["unit"] == "%" and edited["unit"] == "":
        return value <= 1 and value == expected / 100
    return original["unit"] == edited["unit"] and value == expected


def _shape(value):
    return re.sub(r"\s+", "", NUMBER.sub("¤", value)).rstrip("。")


def _compare(fact, statement):
    original = _normalized(fact["observation"])
    if statement == original:
        return "exact", "与采纳的技术观测一致。"
    observed = fact["metrics"]
    readings = list(_read(statement))
    for expected, actual in zip(observed, readings, strict=False):
        if not _equivalent(expected, actual):
            side = f"{expected['side']} 侧" if expected["side"] else ""
            actual_side = f"{actual['side']} 侧" if actual["side"] else ""
            return "conflict", (
                f"{expected['name']}与卡片不符，原值 {side}{expected['value']}{expected['unit']}，"
                f"正文 {actual_side}{actual['value'][:32]}{actual['unit']}。"
            )
    if any(term in statement and term not in original for term in SUBJECT.values()):
        return "conflict", "指标与所引证据卡不符，请核对卡号和指标名称。"
    if len(readings) > len(observed):
        return "conflict", "正文增加了证据卡未记载的数值，请分开陈述并注明出处。"
    if len(readings) == len(observed) and _shape(original) == _shape(statement):
        return "exact", "指标、方向与原值相符。"
    return "verify", "观测被改写或缺项，请对照原文复核语义与判断边界。"


def verify_lines(text, facts, *, history=False):
    """Line numbers use the original text; no offset conversion across JS/Python."""
    lookup = {fact["key"]: fact for fact in facts}
    results = []
    history = history or any(f["card_id"] == "S28" for f in facts)
    lines = text.split("\n")
    controlled = set()
    for line, raw in enumerate(lines, 1):
        if line in controlled:
            continue
        value = _normalized(raw.strip())
        refs = list(REFERENCE.finditer(value))
        no_source = TECHNICAL.search(value) and NUMBER.search(REFERENCE.sub("", value))
        compact = re.sub(r"[\s\u200b-\u200f\ufeff]", "", value)
        if history and not any(m[2] == "S28" for m in refs) and _HISTORY_CLAIM.search(compact):
            results.append(
                {
                    "line": line,
                    "key": "",
                    "state": "verify",
                    "message": "请核对演变记录的取材方向与复核范围。不能据此推断全覆盖、复制方向、创作时间或权属。",
                }
            )
        elif not refs and TECHNICAL.search(value) and NUMBER.search(value):
            results.append(
                {
                    "line": line,
                    "key": "",
                    "state": "verify",
                    "message": "技术数值缺少同一行的证据卡引用，请补充来源或标明待核。",
                }
            )
        elif lookup and not refs and INFERENCE.search(value):
            results.append(
                {
                    "line": line,
                    "key": "",
                    "state": "verify",
                    "message": "这行涉及来源或责任推断，请核实是否有技术观测以外的独立依据。",
                }
            )
        for i, match in enumerate(refs):
            key = f"{match[1]}:{match[2] or ''}"
            fact = lookup.get(key)
            stop = refs[i + 1].start() if i + 1 < len(refs) else len(value)
            statement = value[match.end() : stop].strip()
            if fact:
                # A trailing citation can follow the number. Attribute it only
                # when unambiguous. Mixed free-form statements require review.
                prefix = value[: match.start()].strip() if len(refs) == 1 else ""
                if (
                    len(refs) == 1
                    and TECHNICAL.search(prefix)
                    and NUMBER.search(prefix)
                    and not statement.strip(" )]】。,.、;")
                ):
                    statement = prefix.rstrip(" ([【,;")
                state, message = _compare(fact, statement)
                if state == "exact" and (match.start() or len(refs) > 1):
                    state, message = "verify", "这行还包含其他陈述，请单独列出每项技术观测。"
                if fact["card_id"] == "S28":
                    if (
                        line < len(lines)
                        and lines[line].strip() == fact["history_evidence"]["scope"]
                    ):
                        controlled.add(line + 1)
                    else:
                        state, message = (
                            "conflict",
                            "演变记录的取材方向或范围说明已改动或缺失，请恢复完整引文。",
                        )
                    if state == "exact" and any(
                        not item["value"].isdigit() for item in _read(statement)
                    ):
                        state, message = "conflict", "版本份数和区间段数须使用已复核的整数。"
            elif no_source:
                state, message = "verify", "未找到对应的结构化技术观测，请核对卡片与引用位置。"
            else:
                continue
            results.append({"line": line, "key": key, "state": state, "message": message})
    return results


def _history_locations(doc, locations):
    """Keep both ends of each interval together and list each file hash once."""
    originals = {}
    for i, loc in enumerate(locations):
        if i % 2 == 0:
            pair = doc.add_paragraph()
            pair.paragraph_format.keep_together = True
            pair.add_run(f"对应第 {i // 2 + 1} 段  ").bold = True
        else:
            pair.add_run("\n目标位置  ")
        end = f"–{loc['end']}" if loc["end"] != loc["start"] else ""
        label = f"{loc['side']} · {loc['label']}  {loc['path']}"
        pair.add_run(f"{label}:{loc['start']}{end}")
        originals[label, loc["file_hash"], loc["snapshot_hash"]] = None
    for label, file_hash, snapshot in originals:
        item = doc.add_paragraph(f"{label}\n快照 SHA-256  {snapshot}\n文件 SHA-256  {file_hash}")
        item.paragraph_format.keep_together = True


def append_index(doc, plan, check):
    facts = {fact["key"]: fact for fact in plan.get("facts", [])}
    history = [key for key, fact in facts.items() if fact["card_id"] == "S28"]
    if not check.get("findings") and not history:
        return
    doc.add_heading("技术事实索引", 2)
    doc.add_paragraph(
        "行号按编辑器正文换行计算。数值一致只表示与所选卡片相符，仍须核查语义和判断边界。"
    )
    grouped = {}
    for item in check["findings"]:
        grouped.setdefault(item["key"], []).append(item)
    for key in history:
        grouped.setdefault(key, [])
    for key, items in grouped.items():
        if not items:
            doc.add_paragraph("仅选作复核材料，正文未引用本项技术观测。")
        for item in items:
            doc.add_paragraph(f"正文第 {item['line']} 行  {item['message']}")
        if key not in facts:
            continue
        fact = facts[key]
        context = fact.get("history_evidence")
        if context:
            record = next(r for r in plan["records"] if r["id"] == fact["evidence_id"])
            doc.add_heading(record["title"], 2)
        if context and context["issue_id"]:
            doc.add_paragraph(f"关联争点 #{context['issue_id']}  {context['issue_title']}")
        doc.add_paragraph(
            f"案件 #{fact['case_id']}  {quote(fact)}\n复核 #{fact['review_id']}  解释版本 {fact['version']}"
            f"\n报告 SHA-256  {fact['result_hash']}\n判断边界  {fact['limit']}"
        )
        if context:
            _history_locations(doc, fact["locations"])
            continue
        for metric in fact["metrics"]:
            if metric["denominator"]:
                doc.add_paragraph(
                    f"{metric['name']}  {metric['value']}{metric['unit']}  分母为{metric['denominator']}"
                )
        for loc in fact["locations"]:
            end = f"–{loc['end']}" if loc["end"] != loc["start"] else ""
            sha = f"\n文件 SHA-256  {loc['file_hash']}" if loc.get("file_hash") else ""
            doc.add_paragraph(
                f"代表位置 {loc['side']}  {loc['path']}:{loc['start']}{end}"
                f"\n快照 SHA-256  {loc['snapshot_hash']}{sha}"
            )
