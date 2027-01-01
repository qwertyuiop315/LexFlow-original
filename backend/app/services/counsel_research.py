"""Bind controlled research paragraphs to human-selected issue versions.

Only a whole, unchanged group of lines can stand for an adopted issue. Free
text can request review but cannot promote itself to a verified quotation.
The release projection takes only source descriptions and quotations. Party
facts, evidence names and the reviewer's comments stay in the internal index.
"""

import re
import unicodedata
from hashlib import sha256

from fastapi import HTTPException

_HEADER = re.compile(r"^争点\s*#\s*(\d+)")
_MARKER = re.compile(
    r"争点\s*#|〔出处|原文摘录|(?:支持|相反)(?:法条|案例)|(?:法源|判例|出处)\s*#|〔内部研究〕"
)
# These cues ask for review. They do not establish the legal force or
# relevance of any source, even when its article number occurs in the brief.
_LAW = re.compile(
    r"第[零〇一二两三四五六七八九十百千万\d]+[条款项]|《[^》\n]{1,160}(?:法|条例|办法|规定|解释|通则|细则|决定|规则|法典|指引)[^》\n]{0,35}》"
    r"|(?:依据|根据|依照|参照|按照|适用|违反|援引|见)[^。；！？\n]{0,40}(?:法|法典|法规|案例|裁判|判例|法律|条例|解释|规定)"
    r"|(?:法律|法典|法条|著作权法|专利法|民法典|合同法|条例|司法解释|相关规定)(?:明确)?(?:要求|认定|规定|禁止|允许|保护|支持|指出)"
    r"|(?:中华人民共和国|民法典|著作权法|专利法|商标法|司法解释|反不正当竞争法|指导性?案例|典型案例|生效裁判)"
    r"|(?:依法|法定|法律上|有权要求|应予支持|无需举证|举证责任倒置)"
    r"|(?:构成|属于|认定为|视为|已经|应当认定|必然|不构成)[^。；！？\n]{0,15}(?:侵权|违法|违约|合理使用|无效|抄袭|实质性相似)"
    r"|(?:一律|即|当然|必定|均属|足以认定)(?:属于|认定为)?(?:侵权|违约|违法|赔偿|无效|免责)"
    r"|(?:侵权|违约)(?:行为|责任|事实)?(?:已经|已|当然)?(?:成立|确定|坐实|无疑)"
    r"|(?:软件著作权|版权|著作权|知识产权)(?:应|当然|均|全部|必然)?(?:归|属于|由)"
    r"|(?:应当|必须|应|须|无需|不得|可以|有权|负有|免于)[^。；！？\n]{0,12}(?:赔偿|承担|支付|停止侵害|返还|履行|举证|免责|追究|赔付|损害|授权|责任|许可|禁止|撤销|解除)"
    r"|(?:法院|法庭|最高院|裁判|判决|判例|类案|本院)(?:曾|已|应|应当|均|一致)?(?:判决|裁判|支持|认为|认定|确认|驳回|裁定|判令|指出)"
    r"|(?:民初|民终|知民终|知民初|民申|再审|行初|行终)\d+号|法释〔?\d+"
)


def _flat(value):
    return " ".join(value.splitlines()).strip()


def _compact(value):
    return re.sub(r"[\s\u200b-\u200f\ufeff]", "", unicodedata.normalize("NFKC", value))


def _validate(source):
    text = source["text"]
    start, end = source["start"], source["end"]
    if not (
        source["kind"] in {"law", "case"}
        and source["direction"] in {"supports", "refutes"}
        and 0 <= start < end <= len(text)
        and text[start:end] == source["excerpt"]
        and source["excerpt"].strip()
        and source["title"].strip()
        and sha256(text.encode()).hexdigest() == source["sha256"]
    ):
        raise HTTPException(409, "采纳的出处、原文摘要或摘录位置已变化，请重新核对争点研究。")


def _citation(source):
    direction = "支持" if source["direction"] == "supports" else "相反"
    kind = "法条" if source["kind"] == "law" else "案例"
    title = _flat(source["title"])
    if source["kind"] == "law" and not title.startswith("《"):
        title = f"《{title}》"
    dated = source["date"] + source.get("date_kind", "")
    pieces = [title, source["article"], source["authority"], source["version"], dated]
    return f"{direction}{kind}  " + " · ".join(_flat(part) for part in pieces if part)


def _introduction(issue):
    """Describe what was chosen, without drawing a legal conclusion."""
    lead = {
        "memo": "评估本项争议时",
        "letter": "就本函所涉争议",
        "claim": "就本项诉讼请求",
        "defense": "就本项答辩意见",
    }[issue["template"]]
    supporting = [item for item in issue["sources"] if item["direction"] == "supports"]
    contrary = [item for item in issue["sources"] if item["direction"] == "refutes"]
    if not supporting:
        return f"{lead}，尚无已采纳的支持依据。"
    numbers = f"援引下列 {len(supporting)} 项依据"
    if contrary:
        numbers += f"，并列明 {len(contrary)} 项相反观点的出处"
    scope = "条文与案例" if any(s["kind"] == "case" for s in issue["sources"]) else "条文"
    if not issue["supports"]:
        return f"{lead}，{numbers}。所引{scope}仅用于法律分析，不证明本案事实。"
    return f"{lead}，{numbers}。相关{scope}所涉情形仍需同本案事实分别比对。"


def _rows(issue):
    """Internal and public lines are generated from one source of truth."""
    yield f"争点 #{issue['issue_id']}  {_flat(issue['title'])}", None
    lead = _introduction(issue)
    yield lead, lead
    # Keep names, personal comments and document paths in the internal index.
    # The editor exposes the state of each class of material separately.
    notes = sum(bool(s["note"]) for s in issue["sources"])
    yield f"〔内部研究〕事实基础  本争点关联 {len(issue['facts'])} 项已确认事实。", None
    yield f"〔内部研究〕支持材料  {len(issue['supports'])} 项。请对照各自的证明范围。", None
    yield f"〔内部研究〕相反材料  {len(issue['refutes'])} 项。相反材料与支持依据分列。", None
    yield f"〔内部研究〕律师意见  {notes} 条复核意见，原文另列于内部附页。", None
    yield (
        f"〔内部研究〕待补项  缺项 {len(issue['gaps'])} 项，另有待核材料 {len(issue['pending'])} 项。",
        None,
    )
    for source in sorted(issue["sources"], key=lambda item: item["direction"] != "supports"):
        cite = _citation(source)
        yield f"{cite} 〔出处 {_flat(source['id'])}〕", cite
        quote = f"原文摘录  “{_flat(source['excerpt'])}”"
        yield quote, quote


def blocks(issues, template):
    result = []
    for issue in issues:
        issue = {**issue, "template": template}
        sources = issue["sources"]
        for source in sources:
            _validate(source)
        warnings, blocking = [], []
        support = [item for item in sources if item["direction"] == "supports"]
        laws = [item for item in support if item["kind"] == "law"]
        if not support:
            blocking.append("没有采纳支持本争点的依据，不能将相反材料当作支持。")
        elif not laws:
            blocking.append("支持侧只有案例，需补充并核对法律依据。")
        if any(item["kind"] == "law" and not item["article"].strip() for item in sources):
            blocking.append("所选法条缺少条号，请复查原始出处。")
        if any(gap != "尚无人工关联的支持材料" for gap in issue["gaps"]):
            blocking.append("争点仍有待补项，请回到争点研究核实并补齐。")
        if not issue["supports"]:
            if template in {"claim", "defense"}:
                blocking.append("本争点缺少关联的支持材料，请另行核对诉辩事实并补充证据。")
            else:
                warnings.append("尚无人工关联的支持材料。研究仅供法律分析，不证明案件事实。")
        if issue["refutes"] or any(s["direction"] == "refutes" for s in sources):
            warnings.append("存在相反材料，请核对适用范围并保留相反出处。")
        if issue["pending"]:
            warnings.append("存在尚待核对的材料，不得作为已确认事实使用。")
        if issue.get("history_refs"):
            warnings.append("演变证据仅涉及复核的局部区间，请核对取材方向和记录缺口。")
        result.append(
            {
                **issue,
                "key": f"issue:{issue['issue_id']}",
                "text": "\n".join(line for line, _ in _rows(issue)),
                "warnings": blocking + warnings,
                "blocked": bool(blocking),
            }
        )
    return result


def _match(lines, block, starts):
    positions = starts.get(str(block["issue_id"]), [])
    if not positions:
        return 1, "conflict", "缺少已选争点的研究段落，请还原全文或返回委托页调整选择。"
    if len(positions) > 1:
        return positions[1], "conflict", "本争点段落重复，请保留一份完整引文。"
    start = positions[0]
    for offset, expected in enumerate(block["text"].split("\n")):
        pos = start + offset
        if pos > len(lines) or lines[pos - 1] != expected:
            if expected.startswith("原文摘录"):
                detail = "摘录有改动或缺失"
            elif expected.startswith("〔内部研究〕") or offset == 1:
                detail = "研究段落或材料摘要已变化"
            elif offset:
                detail = "出处、条号、版本或支持方向与采纳记录不符"
            else:
                detail = "争点标题与选定版本不符"
            return min(pos, len(lines)), "conflict", detail + "，请还原原文并另行陈述意见。"
    if block["blocked"]:
        return start, "verify", " ".join(block["warnings"])
    return start, "exact", "出处、方向和摘录与采纳版本一致。" + " ".join(block["warnings"])


def verify(text, selected):
    """Keep original editor line numbers, including blank lines and CRLF."""
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    normalized = [_compact(line) for line in lines]
    starts = {}
    for number, value in enumerate(normalized, 1):
        if match := _HEADER.match(value):
            starts.setdefault(match[1], []).append(number)
    findings = []
    controlled = set()
    for block in selected:
        number, state, message = _match(lines, block, starts)
        findings.append({"line": number, "key": block["key"], "state": state, "message": message})
        if state != "conflict":
            controlled.update(range(number, number + len(block["text"].split("\n"))))
    for number, value in enumerate(normalized, 1):
        if number in controlled:
            continue
        if _MARKER.search(value):
            state, message = "conflict", "此处引用未选定的研究材料或已更改引文，请核对并还原。"
        elif _LAW.search(value):
            state, message = "verify", "此处法条、裁判或法律主张没有可核对的采纳出处，请核实依据。"
        else:
            continue
        findings.append({"line": number, "key": "", "state": state, "message": message})
    # An authentic legal quotation may itself discuss figures or a legal
    # conclusion. It is not a technical claim by the author of this draft.
    masked = "\n".join(
        "已采纳研究材料" if i in controlled else raw for i, raw in enumerate(lines, 1)
    )
    return findings, masked


def apply(check, findings):
    check["research_findings"] = findings
    states = {f["state"] for f in findings}
    outcome = next((s for s in ("conflict", "verify", "exact") if s in states), "none")
    check["checks"]["research"] = outcome
    if outcome == "conflict":
        if check["status"] != "NEEDS_BUSINESS_REVISION":
            check.update(status="NEEDS_BUSINESS_REVISION", owner="起草人", actions=[])
        check["actions"].append("争点研究引文不符，请还原已采纳段落或调整选材。")
    elif outcome == "verify":
        if check["status"] == "PASS":
            check.update(status="NEEDS_USER_CONFIRMATION", actions=[])
        check["actions"].append("存在缺少支持的法律主张或争点待补项，请核对出处。")


def public_lines(plan, check):
    starts = {
        f["key"]: f["line"] for f in check.get("research_findings", []) if f["state"] == "exact"
    }
    return {
        starts[block["key"]] + offset: item
        for block in plan.get("research_blocks", [])
        for offset, (_, item) in enumerate(_rows(block))
    }


def private_values(plan, history_private=()):
    # A second copy of a private note outside its controlled section must
    # not follow the lawyer into the external package.
    for value in history_private:
        if value:
            yield _compact(value)
    for block in plan.get("research_blocks", []):
        for source in block["sources"]:
            for field in ("note", "reviewer"):
                if source[field]:
                    yield _compact(source[field])
        for field in ("facts", "supports", "refutes", "pending", "gaps"):
            for value in block[field]:
                yield _compact(value)
                content = re.sub(
                    r"^(?:事实|证据表|区间证据|演变证据) #\d+(?: · 复核 #\d+)?\s+", "", value
                )
                if content != value:
                    yield _compact(content)


def contains_private(line, private):
    compact = _compact(line)
    return any(
        value and (value == compact or (len(value) > 1 and value in compact)) for value in private
    )


def append_index(doc, plan, check):
    if not plan.get("research_blocks") and not check.get("research_findings"):
        return
    doc.add_heading("争点研究与出处索引", 2)
    for item in check["research_findings"]:
        doc.add_paragraph(f"正文第 {item['line']} 行  {item['message']}")
    for block in plan.get("research_blocks", []):
        doc.add_heading(f"争点 #{block['issue_id']}  {block['title']}", 2)
        doc.add_paragraph(f"研究版本  {block['version']}")
        for field, name in (
            ("facts", "关联事实"),
            ("supports", "支持材料"),
            ("refutes", "相反材料"),
            ("pending", "待核材料"),
            ("gaps", "待补项"),
        ):
            doc.add_paragraph(name + "  " + ("；".join(block[field]) or "暂无"))
        for ref in block.get("history_refs", []):
            if any(r["id"] == ref["artifact_id"] for r in plan.get("records", [])):
                doc.add_paragraph(
                    f"演变证据 #{ref['artifact_id']} 的选定区间与摘要见技术事实索引。"
                )
                continue
            doc.add_paragraph(
                f"演变证据 #{ref['artifact_id']} · S28  复核 #{ref['review_id']}\n"
                f"解释 SHA-256  {ref['version']}\n{ref['scope']}"
            )
        for source in block["sources"]:
            doc.add_paragraph(
                _citation(source) + "\n" + source["url"] + "\n摘录  " + source["excerpt"]
            )
            doc.add_paragraph(
                f"出处 {source['id']} · 复核 #{source['review_id']} · {source['reviewer']}\n"
                f"原文字符范围 [{source['start']}, {source['end']}) · SHA-256  {source['sha256']}\n"
                f"律师意见（内部）  {source['note'] or '未填写'}"
            )
