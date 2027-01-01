"""P20 local counsel templates.

Template interface:
public_view(state) = {items:[{id,title,category,body,prompt,fields:string[],...}],default:string,prompts:{...}}.
Default template id 'plain', body '{{正文}}'; an empty id means plain. '{{正文}}' is auto-filled
with ai_text. Other {{字段}} are keyed in fields using the exact Chinese label; all required.
context returns {title,prompt,body}. Keep fields outside AI calls. Text can be up to 32000 chars.
"""

import base64
import copy
import hashlib
import io
import json
import re
import uuid
from bisect import bisect_right

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from fastapi import HTTPException

from . import p21_word

MAX_BODY = 32000
MAX_DOCX = 2_000_000
TOKEN = re.compile(r"\{\{([\w\u4e00-\u9fff·（）-]{1,32})\}\}")
BAD = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")

# Stable ids are persisted as defaults, so titles can evolve independently.
CATALOG = [
    ("plain", "自由起草", "通用", "{{正文}}", ""),
    (
        "memo",
        "案件分析备忘录",
        "内部办案",
        "案件分析备忘录\n案由　{{案由}}\n{{正文}}\n经办人　{{经办人}}",
        "依次列出已知事实、争点、反向材料和待补证事项。",
    ),
    (
        "claim",
        "民事起诉状",
        "民事诉讼",
        "民事起诉状\n原告　{{原告}}\n被告　{{被告}}\n{{正文}}\n此致\n{{管辖法院}}\n具状人　{{具状人}}\n{{日期}}",
        "按诉讼请求、事实与理由、证据目录分段。未知金额和管辖依据留待核对。",
    ),
    (
        "defense",
        "民事答辩状",
        "民事诉讼",
        "民事答辩状\n答辩人　{{答辩人}}\n被答辩人　{{被答辩人}}\n{{正文}}\n此致\n{{管辖法院}}\n{{日期}}",
        "对应每项主张写明答辩意见和依据，区分不认可与尚待核实。",
    ),
    (
        "appeal",
        "民事上诉状",
        "民事诉讼",
        "民事上诉状\n上诉人　{{上诉人}}\n被上诉人　{{被上诉人}}\n原审案号　{{案号}}\n{{正文}}\n此致\n{{法院}}\n{{日期}}",
        "区分上诉请求、原审争点和对应理由。",
    ),
    (
        "argument",
        "代理词",
        "民事诉讼",
        "代理词\n案号　{{案号}}\n{{正文}}\n代理人　{{代理人}}",
        "逐项陈述争点、证据依据、相反观点和回应。",
    ),
    (
        "letter",
        "律师函",
        "非诉业务",
        "律师函\n致　{{收件人}}\n{{正文}}\n{{律师事务所}}\n{{日期}}",
        "先列明受托事项和事实基础，再列请求及保留意见。不要擅自增加期限或承诺。",
    ),
    (
        "opinion",
        "法律意见书",
        "非诉业务",
        "法律意见书\n致　{{委托方}}\n{{正文}}\n{{出具单位}}\n{{日期}}",
        "说明审查范围、前提、事实基础、争议和保留意见，标出待核法源。",
    ),
    (
        "diligence",
        "尽职调查报告",
        "非诉业务",
        "尽职调查报告\n项目　{{项目}}\n{{正文}}",
        "逐项说明已审资料、缺口和待核风险。",
    ),
    (
        "contract",
        "合同审查意见",
        "合同业务",
        "合同审查意见\n合同　{{合同名称}}\n{{正文}}",
        "按条款原文、风险、建议修改文本排列。",
    ),
    (
        "risk",
        "合同风险分析",
        "合同业务",
        "合同风险分析\n合同　{{合同名称}}\n{{正文}}",
        "按履约节点整理风险、影响和应对。",
    ),
    (
        "changes",
        "合同修改建议",
        "合同业务",
        "合同修改建议\n合同　{{合同名称}}\n{{正文}}",
        "原文与建议分栏标识，避免把修改建议写成已确定条款。",
    ),
    (
        "list",
        "证据目录",
        "证据材料",
        "证据目录\n案号　{{案号}}\n{{正文}}",
        "逐项标明证据编号、来源、证明目的和局限。",
    ),
    (
        "cross",
        "质证意见",
        "证据材料",
        "质证意见\n案号　{{案号}}\n{{正文}}",
        "围绕真实性、合法性、关联性与证明力逐项说明，注明待核事项。",
    ),
    (
        "proof",
        "举证说明",
        "证据材料",
        "举证说明\n{{正文}}\n提交人　{{提交人}}",
        "对应每个待证事实列举支持材料和局限。",
    ),
    (
        "software",
        "软件侵权分析",
        "知识产权",
        "软件侵权分析\n软件　{{软件名称}}\n{{正文}}",
        "分别审查权属、接触可能性、相似性及合法来源抗辩，说明材料不足之处。",
    ),
    (
        "similar",
        "实质性相似分析",
        "知识产权",
        "实质性相似分析\n{{正文}}",
        "区分公共成分和具体表达，列出待核比对范围及反例。",
    ),
    (
        "technical",
        "技术比对意见",
        "知识产权",
        "技术比对意见\n{{正文}}",
        "明确比对范围、解析失败情况和观察局限，不把技术相似度直接当作法律结论。",
    ),
    (
        "enforce",
        "强制执行申请书",
        "执行业务",
        "强制执行申请书\n申请人　{{申请人}}\n被申请人　{{被申请人}}\n{{正文}}\n此致\n{{法院}}\n{{日期}}",
        "分列执行依据、请求、计算过程和未核事项。",
    ),
    (
        "property",
        "财产调查申请书",
        "执行业务",
        "财产调查申请书\n申请人　{{申请人}}\n{{正文}}\n此致\n{{法院}}",
        "依次写调查请求、线索来源和必要性。",
    ),
    (
        "hearing",
        "庭审提纲",
        "内部办案",
        "庭审提纲\n案号　{{案号}}\n{{正文}}",
        "整理争点、发问清单、质证和补证计划。",
    ),
    (
        "questions",
        "询问提纲",
        "内部办案",
        "询问提纲\n询问对象　{{询问对象}}\n{{正文}}",
        "按待核事实分组提出中性问题，指出每组问题的核验目的。",
    ),
]


def _fail(message):
    raise HTTPException(422, message)


def _text(value, limit, required=False):
    if (
        not isinstance(value, str)
        or len(value) > limit
        or BAD.search(value)
        or (required and not value.strip())
    ):
        _fail(f"请核对文本内容，长度上限为 {limit} 个字符。")
    return value.replace("\r\n", "\n").replace("\r", "\n")


def _fields(body):
    keys = TOKEN.findall(body)
    rest = TOKEN.sub("", body)
    reserved = {
        "constructor",
        "prototype",
        "__proto__",
        "toString",
        "toLocaleString",
        "valueOf",
        "hasOwnProperty",
        "isPrototypeOf",
        "propertyIsEnumerable",
        "__defineGetter__",
        "__defineSetter__",
        "__lookupGetter__",
        "__lookupSetter__",
    }
    if (
        "{{" in rest
        or "}}" in rest
        or "{{{" in body
        or "}}}" in body
        or reserved.intersection(keys)
        or keys.count("正文") > 1
        or len(keys) > 80
    ):
        _fail("变量请使用双花括号和简短名称。正文只可出现一次，变量合计不超过 80 处。")
    return list(dict.fromkeys(k for k in keys if k != "正文"))


def _builtins():
    return {
        k: {
            "id": k,
            "title": t,
            "category": cat,
            "body": body,
            "prompt": prompt,
            "version": 1,
            "builtin": True,
        }
        for k, t, cat, body, prompt in CATALOG
    }


def _item(state, key):
    if not isinstance(key, str):
        _fail("模板编号无效。")
    key = key or "plain"
    if key in state.get("library", {}):
        return state["library"][key][-1]
    item = _builtins().get(key)
    if not item:
        raise HTTPException(409, "模板已移除，请刷新后重新选择。")
    return item


def _visible(item):
    return {
        **{k: v for k, v in item.items() if k != "layout"},
        "fields": _fields(item["body"]),
        "word": bool(item.get("layout")),
        "layoutSummary": item.get("layout", {}).get("summary"),
    }


def public_view(state):
    items = [_visible(v) for v in _builtins().values()]
    for versions in state.get("library", {}).values():
        items.append({**_visible(versions[-1]), "history": [_visible(v) for v in versions[:-1]]})
    return {
        "items": items,
        "default": state.get("default", "plain"),
        "prompts": dict(state.get("prompts", {})),
    }


def context(state, space_id, case_id, template_id):
    v = _item(state, template_id)
    prompts = state.get("prompts", {})
    layers = [
        ("个人", prompts.get("personal")),
        ("风格", prompts.get("style")),
        ("工作区", prompts.get(f"space:{space_id}") if space_id else ""),
        ("案件", prompts.get(f"case:{case_id}") if case_id else ""),
        ("模板", v["prompt"]),
    ]
    return {
        "title": v["title"],
        "body": v["body"],
        "prompt": "\n".join(f"【{name}】{text}" for name, text in layers if text),
    }


def _style(text):
    text = _text(text, 1000000, True)
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    heading = (
        "采用中文序号分节"
        if any(re.match("[一二三四五六七八九十]+、", s) for s in lines)
        else "按主题分段"
    )
    quote = "引文使用方括号编号" if re.search(r"\[[^\]]{1,12}\]", text) else "引文注明依据"
    tone = (
        "采用审慎、保留条件的表述"
        if re.search("尚需|可能|暂未|待核|未能", text)
        else "采用简洁正式的书面表达"
    )
    length = "优先短段" if sum(map(len, lines)) < 75 * len(lines) else "每段围绕一个论点充分展开"
    return "，".join((heading, length, tone, quote)) + "。"


def _format_line(paragraph, source, filled, values):
    runs = paragraph.findall(qn("w:r"))
    ends = [int(r.attrib.pop("end", "0")) for r in runs]
    if len(runs) == 1 or ends[-1] != len(source):
        runs[0].text = filled
        for run in runs[1:]:
            paragraph.remove(run)
        return
    # A placeholder can span multiple runs. The value inherits the first brace's style.
    pieces = [[] for _ in runs]
    start = 0
    for token in TOKEN.finditer(source):
        for i in range(start, token.start()):
            pieces[bisect_right(ends, i)].append(source[i])
        pieces[bisect_right(ends, token.start())].append(values[token.group(1)])
        start = token.end()
    for i in range(start, len(source)):
        pieces[bisect_right(ends, i)].append(source[i])
    for r, chars in zip(runs, pieces, strict=True):
        r.text = "".join(chars)


def _word(value):
    try:
        raw = base64.b64decode(_text(value, 2700000, True), validate=True)
        if len(raw) > MAX_DOCX:
            _fail("Word 模板请控制在 2 MB 以内。")
        return p21_word.ingest(raw)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "无法解析 Word 模板，请使用未加密的 .docx。") from exc


def _prune_packages(state):
    """Template copies and revisions share the same stripped OPC package."""
    if "packages" in state:
        used = {
            v.get("layout", {}).get("ref") for group in state["library"].values() for v in group
        }
        state["packages"] = {k: v for k, v in state["packages"].items() if k in used}
        if not state["packages"]:
            del state["packages"]


def update(state, payload):
    if not isinstance(payload, dict):
        _fail("模板参数无效。")
    result = copy.deepcopy(state)
    library = result.setdefault("library", {})
    action = payload.get("action")
    if action == "prompts":
        values = payload.get("values")
        if not isinstance(values, dict) or len(values) > 4:
            _fail("提示词参数无效。")
        prompts = result.setdefault("prompts", {})
        for key, value in values.items():
            if not isinstance(key, str) or not re.fullmatch(
                r"personal|style|space:[\w-]{1,80}|case:\d{1,16}", key
            ):
                _fail("提示词范围无效。")
            value = _text(value, 1200).strip()
            if value:
                prompts[key] = value
            else:
                prompts.pop(key, None)
        if len(prompts) > 500:
            _fail("请清理不再使用的提示词。")
        return result
    if action == "style":
        result.setdefault("prompts", {})["style"] = _style(payload.get("source"))
        return result
    key = _text(payload.get("id", ""), 80)
    if action == "default":
        result["default"] = _item(state, key)["id"]
        return result
    if key:
        current = _item(state, key)
        if current["builtin"]:
            _fail("内置模板只读，请复制后编辑。")
        if payload.get("version") != current["version"]:
            raise HTTPException(409, "模板已变更，请重新打开。")
        versions = library[key]
    else:
        if action != "save":
            _fail("请指定模板。")
        if len(library) >= 50:
            _fail("请先清理不再使用的自建模板。")
        key = uuid.uuid4().hex
        versions = library[key] = []
        current = _item(state, payload.get("copy_from", ""))
    if action == "delete":
        del library[key]
        _prune_packages(result)
        if result.get("default") == key:
            result["default"] = "plain"
        return result
    if action == "rollback":
        entry = next(
            (dict(v) for v in versions[:-1] if v["version"] == payload.get("target")), None
        )
        if entry is None:
            _fail("目标版本不存在。")
    elif action == "save":
        entry = {
            "id": key,
            "title": _text(payload.get("title"), 80, True).strip(),
            "category": _text(payload.get("category", "我的模板"), 32, True).strip(),
            "prompt": _text(payload.get("prompt", ""), 1200).strip(),
            "builtin": False,
        }
        if "docx" in payload:
            body, entry["layout"] = _word(payload["docx"])
            package = entry["layout"].pop("package")
            ref = hashlib.sha256(package.encode("ascii")).hexdigest()
            entry["layout"]["ref"] = ref
            result.setdefault("packages", {})[ref] = package
        else:
            body = _text(payload.get("body"), MAX_BODY, True)
            if current.get("layout") and payload.get("word", True):
                if current["body"].count("\n") != body.count("\n"):
                    _fail("保留 Word 排版时不能增删行，请取消保留排版或重新导入。")
                entry["layout"] = current["layout"]
                if "ref" in entry["layout"]:
                    entry["layout"] = p21_word.edit(entry["layout"], current["body"], body)
        entry["body"] = _text(body, MAX_BODY, True)
        _fields(body)
    else:
        _fail("未知模板操作。")
    entry["version"] = versions[-1]["version"] + 1 if versions else 1
    versions.append(entry)
    del versions[:-12]
    _prune_packages(result)
    if (
        sum(
            len(v["body"]) + len(json.dumps(v.get("layout", {}), ensure_ascii=False))
            for group in library.values()
            for v in group
        )
        + sum(map(len, result.get("packages", {}).values()))
        > 16000000
    ):
        _fail("模板容量已满，请删除旧模板或简化排版。")
    return result


def _fill(item, fields, ai_text):
    keys = _fields(item["body"])
    if not isinstance(fields, dict) or set(fields) != set(keys):
        _fail("请按模板填写全部字段。")
    values = {k: _text(fields[k], 4000, True) for k in keys}
    values["正文"] = _text(ai_text, 64000, "{{正文}}" in item["body"])
    lines = [TOKEN.sub(lambda m: values[m.group(1)], line) for line in item["body"].split("\n")]
    if sum(map(len, lines)) + len(lines) - 1 > 96000:
        _fail("填入后的文稿过长。")
    return lines, values


def render(state, template_id, fields, ai_text):
    return "\n".join(_fill(_item(state, template_id), fields, ai_text)[0])


def export_docx(state, template_id, fields, ai_text):
    item = _item(state, template_id)
    lines, replacements = _fill(item, fields, ai_text)
    if "ref" in item.get("layout", {}):
        ref = item["layout"]["ref"]
        package = state.get("packages", {}).get(ref, "")
        if not package or hashlib.sha256(package.encode()).hexdigest() != ref:
            raise HTTPException(409, "模板版式校验失败，请重新导入 Word。")
        return p21_word.render(
            {**item["layout"], "package": package}, item["body"], replacements, TOKEN
        )
    doc = Document()
    doc.core_properties.title = item["title"]
    if item.get("layout"):
        values = iter(zip(item["body"].split("\n"), lines, strict=True))
        for part in ("header", "body", "footer"):
            if part not in item["layout"]:
                continue
            root = parse_xml(item["layout"][part])
            for p in root.iter(qn("w:p")):
                source, filled = next(values)
                _format_line(p, source, filled, replacements)
            if part == "body":
                for block in list(root):
                    if block.tag == qn("w:sectPr"):
                        for prop in list(block):
                            section = doc._element.body.sectPr
                            existing = section.find(prop.tag)
                            if existing is not None:
                                section.replace(existing, prop)
                            else:
                                section.append(prop)
                    else:
                        doc._element.body.insert_element_before(block, "w:sectPr")
            else:
                target = getattr(doc.sections[0], part)._element
                target[:] = list(root)
    else:
        for line in lines:
            for paragraph in line.split("\n"):
                doc.add_paragraph(paragraph)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()
