"""Offline document analysis. Uploaded code is parsed only, never imported."""

import asyncio
import importlib
import re
import sys
import json
import os
from pathlib import Path
from collections import Counter
from provider import canonical, digest
from style_model import score, load, ROOT

GRAMMARS = {
    "py": "python",
    "c": "c",
    "cpp": "cpp",
    "cc": "cpp",
    "js": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "tsx": "typescript",
    "java": "java",
    "go": "go",
    "cs": "c_sharp",
    "rs": "rust",
}
FORMATS = {"txt", "md", *GRAMMARS}
LIMIT = 512 * 1024
DECL = re.compile(
    r"(?:generated|written|created|assisted) (?:by|with) (?:openai |github )?(?:chatgpt|gpt[-\d.]*|claude|copilot|gemini|deepseek|人工智能|AI\b)|(?:由|使用|借助|通过)(?:人工智能|AI|ChatGPT|Claude|DeepSeek|通义千问|豆包|文心一言)(?:辅助|自动)?(?:生成|撰写|编写)|作为(?:一个|一名)?(?:AI|人工智能|语言模型)",
    re.I,
)
HIDDEN = re.compile("[\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")


def validate(data):
    if len(data) > LIMIT:
        raise ValueError("单份文本或源码上限 512 KiB")
    try:
        t = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeError as e:
        raise ValueError("请使用 UTF-8 编码") from e
    if not t.strip() or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", t):
        raise ValueError("请提供非空纯文本或源码")
    if t.count("\n") >= 10000 or any(len(line) > 12000 for line in t.split("\n")):
        raise ValueError("文件超过一万行或单行过长，请分段提交")
    return t


def language(name):
    if (
        not name
        or len(name) > 160
        or not name.isprintable()
        or any(c in name for c in "/\\:")
    ):
        raise ValueError("请使用单个文件名")
    ext = Path(name).suffix.lower()[1:]
    if ext not in FORMATS:
        raise ValueError("暂不支持该后缀")
    return ext


def functions(text, ext):
    from tree_sitter import Parser, Language

    grammar = GRAMMARS[ext]
    module = importlib.import_module("tree_sitter_" + grammar)
    attr = (
        "language_tsx"
        if ext == "tsx"
        else "language_typescript"
        if grammar == "typescript"
        else "language"
    )
    root = Parser(Language(getattr(module, attr)())).parse(text.encode()).root_node
    stack = [root]
    spans = []
    while stack:
        node = stack.pop()
        if node.type in (
            "function_definition",
            "function_item",
            "function_declaration",
            "method_declaration",
            "method_definition",
            "constructor_declaration",
            "arrow_function",
            "function_expression",
            "local_function_statement",
        ):
            name = node.child_by_field_name("name")
            if not name and node.parent and grammar not in ("c", "cpp"):
                name = node.parent.child_by_field_name("name")
            if not name and (decl := node.child_by_field_name("declarator")):
                name = decl
                while inner := name.child_by_field_name("declarator"):
                    name = inner
            spans.append(
                (
                    node.start_point.row,
                    node.end_point.row,
                    (name.text.decode()[:100] if name else "匿名函数"),
                )
            )
        else:
            stack.extend(reversed(node.named_children))
    return spans, root.has_error


def blocks(lines, code, spans):
    if not code:
        for i, line in enumerate(lines):
            if line.strip():
                yield i, i, "段落"
        return
    cursor = 0
    for a, b, name in spans:
        if cursor < a and any(line.strip() for line in lines[cursor:a]):
            yield cursor, a - 1, "文件级"
        yield a, b, name
        cursor = b + 1
    if cursor < len(lines) and any(line.strip() for line in lines[cursor:]):
        yield cursor, len(lines) - 1, "文件级"


def analyze(data, filename, *, test_local_scores=False):
    text = validate(data)
    ext = language(filename)
    code = ext in GRAMMARS
    lang = ext if code else "cn"
    lines = text.split("\n")
    spans = []
    error = False
    if code:
        try:
            spans, error = functions(text, ext)
        except (ImportError, AttributeError, ValueError, TypeError):
            error = True
    scoring_disabled = os.getenv("LEXFLOW_ORIGIN_STYLE_DISABLED") == "1"
    try:
        model = (
            None
            if scoring_disabled
            else load(lang)
            if lang in ("cn", "py", "c")
            else None
        )
    except (ValueError, KeyError, OSError):
        model = None
    parts = list(blocks(lines, code, spans))

    seen = Counter("\n".join(lines[a : b + 1]).strip() for a, b, _ in parts)
    units = []
    marks = 0
    chars = 0
    templates = 0
    for i, (a, b, name) in enumerate(parts):
        content = "\n".join(lines[a : b + 1])
        tags = []
        if DECL.search(content):
            tags.append("出现生成相关措辞，需核对引用或否定语境")
            marks += 1
        if HIDDEN.search(content):
            tags.append("存在零宽或方向控制字符")
            chars += 1
        template = seen[content.strip()] > 1 or bool(
            re.search(
                r"(?i)do not edit|auto.generated|@generated|^\s*(?:原告|被告|此致|具状人|法定代表人)[：:\s]|^\s*>",
                content,
            )
        )
        if template:
            tags.append("重复、引用或模板候选")
            templates += 1
        reason = ""
        if template:
            reason = "模板干扰"
        elif code and error:
            reason = "语法不完整或解析器不可用"
        elif code and not test_local_scores:
            reason = "仅定位，不对函数打分"
        elif code and name == "文件级":
            reason = "非函数区域"
        elif not model:
            reason = "已关闭本地实验评分" if scoring_disabled else "无适用模型"
        elif len(content) > 20000:
            reason = "超出单元评分预算"
        value = None if reason else score(content, lang, model[0])
        if value is None and not reason:
            reason = "中文不足 80 字或代码不足 180 字符及 6 行"
        if value is not None and value <= 0.2 and DECL.search(content):
            tags.append("措辞与低分并存，请核查上下文和版本记录")
        if value is not None and 0.2 < value < 0.8:
            reason = "分数处于拒判区间"
        units.append(
            dict(
                label=name if code else f"段落 {i + 1}",
                start=a + 1,
                end=b + 1,
                sha256=digest(content.encode()),
                tags=tags,
                score=value,
                reason=reason,
            )
        )
    decision = sum(not u["reason"] for u in units)
    whole = None
    if code and model and not error and not templates and len(text) <= 20000:
        whole = score(text, lang, model[0])
    info = dict(
        file_score=whole,
        filename=filename,
        parser=("Tree-sitter · " + GRAMMARS[ext] if code else "非空自然行"),
        parse_error=error,
        lines=len(lines),
        functions=len(spans),
        units=units,
        eligible=decision,
        wording=marks,
        hidden=chars,
        templates=templates,
        generation_coverage=None,
        experimental=True,
        scoring_disabled=scoring_disabled,
        model=lang if model else None,
        model_sha256=model[1] if model else None,
    )
    return dict(
        document=info,
        kind="code" if code else "text",
        format=ext,
        engine="LexFlow Style · v1",
        engine_sha256=digest(
            Path(__file__).read_bytes() + (ROOT / "style_model.py").read_bytes()
        ),
        raw_sha256=digest(canonical(info)),
        level="experimental",
        card=dict(
            observation=f"已定位 {len(units)} 个单元，{marks} 处含生成相关措辞，{chars} 处含不可见字符。",
            support="可按原件行号和片段摘要复核。实验分数仅用于筛选复核位置。",
            alternative="引用、编辑器格式、自动脚手架与常用文书模板都会影响结果。",
            limit=(
                "本地实验评分已关闭，仅显示定位与规则线索。"
                if scoring_disabled
                else "外部代码测试存在误报和大量拒判，低分不能排除模型改写。"
                if lang in ("py", "c") and model
                else "中文跨领域测试漏检较多，尤其是法律问答和混合文本。低分不能排除生成。"
                if model
                else "无适用模型，仅显示定位与规则线索。"
            )
            + "分数不代表 AI 创作比例，无法认定生成工具、作者或权属。",
            next="核对版本提交、脚手架与生成日志，优先检查生成声明。"
            if code
            else "核对原稿、修订历史、引用来源和生成记录，保留编辑过程。",
        ),
    )


async def detect(path, filename):
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-B",
        str(Path(__file__).with_name("document_worker.py")),
        str(path),
        filename,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={
            k: os.environ[k]
            for k in (
                "SYSTEMROOT",
                "SystemRoot",
                "PATH",
                "TEMP",
                "TMP",
                "LEXFLOW_ORIGIN_STYLE_DISABLED",
            )
            if k in os.environ
        },
    )
    try:
        raw, _ = await asyncio.wait_for(proc.communicate(), 20)
        if proc.returncode:
            raise ValueError("document worker failed")
        return json.loads(raw)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
