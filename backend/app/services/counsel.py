"""Local adaptations of the three partner workflows. No database or network writes."""

import base64
import re
import unicodedata
from io import BytesIO

from . import counsel_facts, counsel_research
from .evidence_cards import digest

SOURCES = {
    "pa1nrui1/legal-skills": "5e39b9c30cc66ece89ff64cdafbeddde80c6b507",
    "fayayy888/legal-document-assistant": "d2b48bcaeda141820dc971102d85df2b3902a8c0",
    "XimilalaXiang/Law": "45c64321b075bbd742c47a8f746eea995e6a1c51",
}
FORMATS = {
    "memo": ("初步法律分析备忘录", ["委托目标", "事实来源", "争议关系", "依据核验", "风险与路径"]),
    "letter": ("律师函", ["委托与材料", "发函目标", "措辞与送达", "律师确认"]),
    "claim": ("民事起诉状", ["原告目标", "管辖与程序", "请求基础", "诉请设计", "举证方案", "起草"]),
    "defense": (
        "民事答辩状",
        ["诉状与送达", "程序审查", "实体争议", "质证准备", "答辩策略", "起草"],
    ),
}
TOPICS = {
    "origin": (
        "生成来源与人工创作过程",
        "原始载体、编辑记录、生成记录及各版文件摘要",
        "核对取得过程和修改时间线，区分模型线索、来源声明和可验证的人工作品贡献。",
    ),
    "software": (
        "源码版本与独立开发",
        "两侧仓库的提交记录、开发日志、第三方依赖与许可文本",
        "归一化会合并不同实现。请区分公共上游、通用功能和有争议的具体表达。",
    ),
    "comparison": (
        "视频使用范围",
        "双方原片、剪辑工程、发布时间和对应时间段的授权材料",
        "抽样命中可能来自公共素材。请逐段标注独立创作部分与共同来源。",
    ),
    "audio": (
        "声音来源与使用方式",
        "本人声音样本、录制环境、使用场景以及授权用途与期限",
        "合成信号不能确定说话人身份。请单独核实可识别性与使用主体。",
    ),
    "visual": (
        "图像来源与传播链",
        "原图、拍摄或制作底稿、发布页面及使用许可",
        "画面异常可能来自后期处理。请保留原始文件并核实发布账户。",
    ),
}


def strategy(request, records, research=None):
    defending = request.side == "respondent"
    gaps = []

    def add(priority, issue, material, risk, action, source="委托信息"):
        gaps.append(
            {
                "priority": priority,
                "issue": issue,
                "material": material,
                "risk": risk,
                "action": action,
                "source": source,
            }
        )

    add(
        "P0",
        "权利链与授权范围",
        "创作底稿、转让或许可协议、授权主体与有效期间",
        "尚不能从技术对应判断权利归属或是否超出许可。",
        "核查对方主张的权利来源，整理己方合法来源和许可材料。"
        if defending
        else "按作品和版本列出权利取得、转让及授权时间线。",
    )
    for record in records:
        if context := record.get("history_evidence"):
            add(
                "P0",
                "核对选定版本的片段与取材方向",
                "选定原件、对应区间、前序记录及共同上游材料",
                context["scope"],
                "回查各版行号与原件摘要，分别核实历史缺口、独立实现及共同来源。",
                f"证据 #{record['id']} · S28",
            )
            continue
        issue, material, action = TOPICS[record["kind"]]
        add(
            "P0",
            issue,
            material,
            record["cards"][0]["limit"],
            action,
            f"证据 #{record['id']} · {record['cards'][0]['id']}",
        )
        if record["kind"] == "origin":
            for card in record["cards"][1:]:
                add(
                    "P0" if card["id"] == "A3" else "P1",
                    {"A2": "定位段落或函数", "A3": "复核模型冲突", "A4": "核查外发范围与返回分数"}[
                        card["id"]
                    ],
                    "原件、对应版本和检测记录",
                    card["limit"],
                    card["support"],
                    f"证据 #{record['id']} · {card['id']}",
                )
        if record["kind"] == "software":
            for card in record["cards"]:
                if card["id"] == "S20":
                    add(
                        "P0",
                        "核对版本先后与共同来源",
                        "固定提交、完整父链、发行包和原始开发记录",
                        card["limit"],
                        "核查首父链以外的合并、移植与历史缺口，将提交时间与独立发布凭据交叉核对。",
                        f"证据 #{record['id']} · S20",
                    )
                elif card["id"] == "S21":
                    add(
                        "P1",
                        "核查开发背景",
                        "原始需求、PR 评审、测试记录及其版本",
                        card["limit"],
                        "对照引用原文、具体函数与测试结果，单独核实开发动机。",
                        f"证据 #{record['id']} · S21",
                    )
        for flag in record["flags"]:
            if flag == "仅限已复核的选定函数区间":
                add(
                    "P0",
                    flag,
                    "两侧源码、固定版本、入选函数与对应区间",
                    "局部对应不能推及整个仓库或用来判断复制方向。",
                    "回查双方文件和行号，注明选取范围，另行核实公共来源。",
                    f"证据 #{record['id']} · S27",
                )
                continue
            if flag == "相似结构存在参数或常量差异":
                add(
                    "P0",
                    flag,
                    "标注函数原文、变更记录与边界用例",
                    "归一化结构相同的实现可能产生不同结果。",
                    "逐项对照操作数顺序、变量复用和常量，记录可能的独立实现。",
                    f"证据 #{record['id']} · S9",
                )
                continue
            add(
                "P0",
                flag,
                "分析范围说明、原件和复测记录",
                "检测范围不完整可能影响比较。",
                "先补齐材料并复测，再决定是否引用。",
                f"证据 #{record['id']}",
            )
    blocks = counsel_research.blocks(research or [], request.template)
    if not records and not blocks:
        add(
            "P0",
            "技术依据",
            "经复核的技术报告及原件",
            "本轮仅有律师录入内容，尚无技术材料可供引用。",
            "检查案件归档并选择已采纳证据。",
        )
    add(
        "P1",
        "行为主体与时间",
        "发布页面、账户主体、取得时间、交易与沟通记录",
        "技术文件无法单独确认行为主体和发生时间。",
        "逐条核对主体、时间和原始载体，区分当事人陈述与已核实材料。",
    )
    if request.template in {"claim", "defense"}:
        add(
            "P0",
            "程序与期限",
            "送达凭证、合同争议解决条款、主体住所及相关事件日期",
            "程序选择和期限尚未核对。",
            "由承办律师核对受理机构、程序节点与具体期限。",
        )
    if request.template == "letter":
        add(
            "P1",
            "发函边界",
            "委托权限、收函主体、联系地址及送达方案",
            "过早披露底稿可能影响后续取证。",
            "先固定材料，再由律师逐句审核对外措辞。",
        )
    if re.search("金额|赔偿|损失|索赔|价款|费用", request.goal):
        add(
            "P1",
            "金额与因果关系",
            "订单、许可费、成本凭证与计算明细",
            "检测比例无法推导赔偿金额。",
            "分别核对计算期间、口径、原始凭证与重复计算项。",
        )
    if blocks:
        for item in blocks:
            add(
                "P0" if item["blocked"] else "P1",
                item["title"],
                "已采纳的法条、案例、相反意见与适用时间",
                " ".join(item["warnings"]) or "采纳仅表示选入本次研究，不能代替适用性判断。",
                "对照出处和原文，另行核实案情差异与适用版本。",
                f"争点 #{item['issue_id']}",
            )
    else:
        add(
            "P2",
            "法律依据核验",
            "有效文本、适用时间及可核对的出处",
            "本轮未联网检索法规和类案。",
            "在定稿前由律师核实适用依据并记录出处。",
        )
    gaps.sort(key=lambda row: row["priority"])
    title, stages = FORMATS[request.template]
    result = {
        "title": title,
        "stages": stages,
        "gaps": gaps,
        "records": records,
        "sources": SOURCES,
        "approach": (
            "逐项回应对方的事实、依据和请求。区分可承认事项、争议事项与需要对方补证的事项。"
            if defending
            else "先固定原始材料，再将每项主张对应到具体行为和证据。对存在其他解释的部分保留核验空间。"
        ),
    }
    result["facts"] = counsel_facts.catalogue(records, request.case_id)
    if blocks:
        result["research_blocks"] = blocks
    result["version"] = digest([request.model_dump(), result])
    return result


def finding_lines(record):
    findings = []
    card = record["cards"][0]
    findings.append(
        f"证据 #{record['id']} · {card['id']}  {record['title']}\n"
        f"技术观测  {card['observation']}\n支持范围  {card['support']}\n判断边界  {card['limit']}"
    )
    if record["kind"] == "origin":
        findings.append(f"复核 #{record['review_id']} · 解释版本 {record['version']}")
        for extra in record["cards"][1:]:
            findings.append(
                f"证据 #{record['id']} · {extra['id']}  {extra['observation']}\n支持范围  {extra['support']}\n判断边界  {extra['limit']}"
            )
    return findings


def compose(request, plan):
    client, other = request.client, request.opponent
    facts, goal = request.facts, request.goal
    evidence = "、".join(f"证据 #{row['id']}" for row in plan["records"]) or "本轮未引用技术报告"
    research = "\n\n".join(block["text"] for block in plan.get("research_blocks", []))
    if research and not plan["records"]:
        evidence = "本节所涉事实以双方提交的证明材料为准"
    concerns = "\n".join(
        f"{index}. {row['issue']}。{row['action']}" for index, row in enumerate(plan["gaps"], 1)
    )
    trace = (
        request.trace_software if request.trace_software is not None else request.template == "memo"
    )
    observations = [
        fact
        for fact in plan.get("facts", [])
        if trace and fact["card_id"] in {"S1", "S6", "S11", "S25", "S26", "S27", "S28"}
    ]
    note = ""
    if observations:
        note = "\n以下技术观测仅供核对，不据此判断复制方向或侵权。\n" + "\n".join(
            counsel_facts.quote(fact) for fact in observations
        )
    if request.template == "letter":
        sections = [
            f"致  {other}",
            f"就{client}委托说明的相关事项，现致函与贵方核实。",
            f"一、需要核对的情况\n据委托人提供的材料，{facts}{note}",
            f"二、沟通事项\n{goal}\n请就上述事项及有关材料来源、使用依据作出书面说明。如有不同意见，请一并提供核对材料。",
            "三、联系与回复\n回复方式及期限【待确认】",
            "【待确认】律师事务所\n承办律师及日期【待确认】",
        ]
    elif request.template == "claim":
        sections = [
            f"原告  {client}\n被告  {other}\n主体信息及送达地址【待确认】",
            f"一、诉讼请求\n{goal}",
            f"二、事实与理由\n原告陈述如下。\n{facts}\n请求基础与适用依据【待核验】",
            f"三、证据和证明目的\n{evidence}。各项证据的来源、证明目的及提交目录【待确认】。{note}",
            "此致\n【待确认】人民法院\n具状人及日期【待确认】",
        ]
    elif request.template == "defense":
        sections = [
            f"答辩人  {client}\n被答辩人  {other}\n案号及送达信息【待确认】",
            f"一、答辩请求\n{goal}",
            f"二、事实与理由\n据答辩人陈述，{facts}\n对各项诉请及程序事项的具体回应【待核验】",
            f"三、证据意见\n{evidence}。具体质证意见及依据【待确认】。{note}",
            "此致\n【待确认】人民法院\n答辩人及日期【待确认】",
        ]
    else:
        findings = []
        for record in plan["records"]:
            if record["kind"] == "software" and not trace:
                findings.append(f"证据 #{record['id']} 已选作复核材料，正文暂未引用技术观测。")
                continue
            linked = [fact for fact in observations if fact["evidence_id"] == record["id"]]
            if linked:
                for fact in linked:
                    if fact["card_id"] == "S28":
                        findings.append(counsel_facts.quote(fact))
                        continue
                    findings.append(
                        f"{counsel_facts.quote(fact)}\n支持范围  {fact['support']}\n判断边界  {fact['limit']}"
                    )
            else:
                findings.extend(finding_lines(record))
            if record["kind"] == "software":
                for extra in record["cards"]:
                    if extra["id"] in ("S20", "S21"):
                        findings.append(
                            f"证据 #{record['id']} · {extra['id']}  {extra['observation']}\n核查线索  {extra['support']}\n判断边界  {extra['limit']}"
                        )
        overview = "\n".join(findings) or "本轮仅有委托陈述，尚无技术报告可供核对。"
        side = "回应方" if request.side == "respondent" else "主张方"
        sections = [
            f"一、委托事项\n委托方  {client}（{side}）\n相对方  {other}\n委托目标  {goal}",
            f"二、委托方陈述（待核实）\n{facts}",
            f"三、技术证据摘要与证明范围\n{overview}",
            f"四、初步研判\n{plan['approach']}\n{plan['gaps'][0]['risk']}",
            f"五、核验与补强顺序\n{concerns}",
            "六、适用依据\n本轮未检索法规或类案，适用依据与出处【待核验】。",
        ]
    if research:
        if request.template == "memo":
            if not plan["records"]:
                sections[2] = (
                    "三、技术证据摘要与证明范围\n未引用技术报告，法条与案例不能替代案件事实证明。"
                )
            sections[3:] = [
                "四、初步研判\n针对已引依据的适用意见【待核验】",
                "五、核验与补强顺序\n补充材料及取证顺序【待确认】",
                "六、适用依据\n" + research,
            ]
        else:
            sections[2] += "\n\n" + research
    return "\n\n".join(sections)


HEADINGS = {
    "claim": ("一、诉讼请求", "二、事实与理由", "三、证据和证明目的"),
    "defense": ("一、答辩请求", "二、事实与理由", "三、证据意见"),
    "letter": ("一、需要核对的情况", "二、沟通事项", "三、联系与回复"),
    "memo": (
        "一、委托事项",
        "二、委托方陈述（待核实）",
        "三、技术证据摘要与证明范围",
        "四、初步研判",
        "五、核验与补强顺序",
        "六、适用依据",
    ),
}


def inspect(text, template, records, research_blocks=()):
    legal, masked = counsel_research.verify(text, research_blocks)
    check = _inspect_structure(masked, template, records, has_research=bool(research_blocks))
    findings = counsel_facts.verify_lines(
        masked,
        counsel_facts.catalogue(records),
        history=any(block.get("history_refs") for block in research_blocks),
    )
    check["findings"] = findings
    check["checks"] = {
        "structure": "revise" if check["status"] == "NEEDS_BUSINESS_REVISION" else "pass",
        "evidence": "current" if records else "none" if research_blocks else "missing",
        "technical": "exact" if findings else "none",
        "placeholders": text.count("【待"),
    }
    if any(item["state"] == "conflict" for item in findings):
        check["checks"]["technical"] = "conflict"
        if check["status"] != "NEEDS_BUSINESS_REVISION":
            check.update(status="NEEDS_BUSINESS_REVISION", owner="起草人", actions=[])
        check["actions"].append("正文与技术证据不符，请按下方行号核对并修改后再导出。")
    elif any(item["state"] == "verify" for item in findings):
        check["checks"]["technical"] = "verify"
        if check["status"] == "PASS":
            check.update(status="NEEDS_USER_CONFIRMATION", actions=[])
        check["actions"].append("有改写或缺少出处的技术陈述，请律师逐项复核。")
    counsel_research.apply(check, legal)
    return check


def _inspect_structure(text, template, records, *, public=False, has_research=False):
    required = HEADINGS[template]
    lines = [line.strip() for line in text.splitlines()]
    if template == "memo":
        # A final memo can drop the draft-only reminder in this heading.
        lines = [required[1] if line == "二、委托方陈述" else line for line in lines]
    positions = [i for i, line in enumerate(lines) if line in required]
    changes = []
    missing = [heading for heading in required if heading not in lines]
    if missing:
        changes.append("请补回或核对章节  " + "、".join(missing))
    elif tuple(lines[i] for i in positions) != required:
        changes.append("请核对章节顺序及重复标题。")
    else:
        for start, end in zip(positions, positions[1:] + [len(lines)], strict=False):
            body = lines[start + 1 : end]
            if template in ("claim", "defense") and "此致" in body:
                body = body[: body.index("此致")]
            if template == "letter" and lines[start] == required[-1]:
                body = body[
                    : next(
                        (i for i, line in enumerate(body) if line.endswith("律师事务所")), len(body)
                    )
                ]
            if not any(body):
                changes.append(f"章节缺少正文  {lines[start]}")
    if re.search(r"必然胜诉|百分之百侵权|已确定侵权|必然侵权|保证胜诉", text):
        changes.append("存在确定性结论，请核对依据并降低表述强度。")
    cards = {str(row["id"]): {c["id"] for c in row["cards"]} for row in records}
    normalized = unicodedata.normalize("NFKC", text)
    for ref, card in re.findall(r"证据\s*#\s*(\d+)(?:[ \t]*·[ \t]*([a-zA-Z]+\d+))?", normalized):
        if ref not in cards:
            changes.append("正文引用了本次未选中的证据编号。")
            break
        if card and card not in cards[ref]:
            changes.append(f"证据 #{ref} 中没有证据卡 {card}。")
            break
    if template == "memo" and not public:
        for record in records:
            if record.get("kind") == "origin" and "\n".join(
                finding_lines(record)
            ) not in text.replace("\r\n", "\n"):
                changes.append(
                    f"证据 #{record['id']} 的来源分析引文、判断边界或版本发生变化，请恢复已采纳原文并在引文外另写意见。"
                )
    if any("S21" in ids for ids in cards.values()):
        links = {link.lower() for row in records for link in row.get("source_links", [])}
        for url in re.findall(
            r"https://github\.com/[\w.-]+/[\w.-]+/(?:commit|pull|issues)/[a-z0-9]+",
            normalized,
            re.I,
        ):
            if url.lower() not in links:
                changes.append("正文中的 GitHub 链接未收录在本轮软件考古证据中。")
                break
        for kind, number in re.findall(r"\b(PR|Issue)\s*#\s*(\d+)", normalized, re.I):
            suffix = ("/pull/" if kind.lower() == "pr" else "/issues/") + number
            if sum(link.endswith(suffix) for link in links) != 1:
                changes.append("PR 或 Issue 编号缺少唯一出处，请核对本轮证据及仓库链接。")
                break
        for token in re.findall(
            r"(?:提交|commit|最远可见样本)\s*([a-f0-9]{7,40})(?![a-f0-9])", normalized, re.I
        ):
            if (
                len(
                    {
                        url.split("/")[-1]
                        for url in links
                        if "/commit/" in url and url.split("/")[-1].startswith(token.lower())
                    }
                )
                != 1
            ):
                changes.append("提交编号缺少唯一出处，请核对本轮证据。")
                break
    if changes:
        return {"status": "NEEDS_BUSINESS_REVISION", "owner": "起草人", "actions": changes}
    if not records and not has_research:
        return {
            "status": "NEEDS_MATERIAL",
            "owner": "承办律师",
            "actions": ["当前仅依据录入内容，补充或核实证明材料。"],
        }
    if "【待" in text:
        return {
            "status": "NEEDS_USER_CONFIRMATION",
            "owner": "承办律师",
            "actions": ["逐项确认正文占位内容、委托权限及依据。"],
        }
    return {
        "status": "PASS",
        "owner": "承办律师",
        "actions": ["结构检查完成。请另行核实事实、法源和最终措辞。"],
    }


def _document():
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin, section.right_margin = Mm(26), Mm(24)
    for name, size, face in [
        ("Normal", 12, "宋体"),
        ("Title", 21, "黑体"),
        ("Heading 1", 16, "黑体"),
        ("Heading 2", 13, "黑体"),
    ]:
        style = doc.styles[name]
        style.font.name, style.font.size = "Times New Roman", Pt(size)
        style.element.rPr.rFonts.set(qn("w:eastAsia"), face)
        style.font.color.rgb = RGBColor.from_string("172E29")
    doc.styles["Normal"].paragraph_format.line_spacing = 1.55
    return doc


def _body(doc, title, text):
    doc.add_heading(title, 0)
    for block in text.replace("\r\n", "\n").split("\n\n"):
        heading, _, body = block.partition("\n")
        if re.match(r"^[一二三四五六]、", heading):
            doc.add_heading(heading, 2)
            if body:
                doc.add_paragraph(body)
        else:
            doc.add_paragraph(block)


def _encoded(doc):
    data = BytesIO()
    doc.save(data)
    return base64.b64encode(data.getvalue()).decode("ascii")


def external_word(title, preview):
    """Build a fresh package from the reviewed public text only."""
    doc = _document()
    _body(doc, title, preview)
    return _encoded(doc)


def word(plan, text, check):
    doc = _document()
    if any(row.get("history_evidence") for row in plan["records"]):
        from docx.shared import Pt

        normal = doc.styles["Normal"].paragraph_format
        normal.line_spacing = 1.35
        normal.space_after = Pt(6)
    section = doc.sections[0]
    section.footer.paragraphs[
        0
    ].text = f"LexFlow    /    分析版本  {plan['version'][:12]}    ·    未签发"
    section.header.paragraphs[0].text = "LexFlow  /  律师审阅初稿  ·  内部使用，未经签发"
    _body(doc, plan["title"] + "（初稿）", text)
    doc.add_page_break()
    doc.add_heading("内部核验附页 · 对外使用前请移除", 1)
    scope = (
        "仅引用本案已采纳的争点研究。" if plan.get("research_blocks") else "未联网检索法规或案例。"
    )
    doc.add_paragraph(scope + " ".join(check["actions"]))
    counsel_facts.append_index(doc, plan, check)
    counsel_research.append_index(doc, plan, check)
    for gap in plan["gaps"]:
        doc.add_heading(f"{gap['priority']}  {gap['issue']}  /  {gap['source']}", 2)
        doc.add_paragraph(
            f"核验原因  {gap['risk']}\n所需材料  {gap['material']}\n建议行动  {gap['action']}"
        )
    for row in plan["records"]:
        if row.get("history_evidence"):
            # Already indexed with the exact issue, side, batch and both ranges.
            continue
        doc.add_heading(f"证据 #{row['id']} · {row['title']}", 2)
        doc.add_paragraph(
            f"复核 #{row['review_id']}\n解释 SHA-256  {row['version']}\n结果 SHA-256  {row['result_hash']}"
        )
        for card in row["cards"]:
            doc.add_paragraph(
                f"{card['id']}  {card['observation']}\n{card['support']}\n判断边界  {card['limit']}"
            )
    return _encoded(doc)
