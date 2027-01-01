"""One isolated, read-only OS Evidence Studio analysis per source snapshot."""

import hashlib
import importlib
import io
import json
import re
import stat
import sys
import zipfile
import zlib
from bisect import bisect_left
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

if __package__:
    from . import software_compat as compat
    from . import software_dialects as dialects
    from . import software_lineage as lineage
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import software_compat as compat
    import software_dialects as dialects
    import software_lineage as lineage

LANGUAGES = {
    ".c": "C",
    ".h": "C/C++ header",
    ".cpp": "C++",
    ".cc": "C++",
    ".hpp": "C/C++ header",
    ".rs": "Rust",
}
LANGUAGES.update(
    {
        ".py": "Python",
        ".java": "Java",
        ".js": "JavaScript",
        ".jsx": "JavaScript",
        ".mjs": "JavaScript",
        ".ts": "TypeScript",
        ".tsx": "TypeScript",
        ".cs": "C#",
        ".go": "Go",
        ".cxx": "C++",
        ".hh": "C/C++ header",
    }
)
GRAMMARS = {
    "C": "c",
    "C++": "cpp",
    "C/C++ header": "cpp",
    "Rust": "rust",
    "Python": "python",
    "Java": "java",
    "Go": "go",
    "JavaScript": "javascript",
    "TypeScript": "typescript",
    "C#": "c_sharp",
}
EXCLUDED = {
    ".git",
    "node_modules",
    "target",
    "build",
    "vendor",
    "third_party",
    "__macosx",
    ".venv",
    "dist",
    "__pycache__",
}
FILE_LIMIT = 512 * 1024
RESOURCES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".ico",
    ".webp",
    ".gif",
    ".css",
    ".scss",
    ".html",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
}


def archive_path(entry, name):
    path = PurePosixPath(entry.filename.replace("\\", "/"))
    if (
        len(path.parts) > 1
        and re.fullmatch(r".+-[a-f0-9]{40}", path.parts[0])
        and name.endswith(path.parts[0][-40:-28] + ".zip")
    ):
        return PurePosixPath(*path.parts[1:])
    return path


def sources(name, blob, hints=None):
    if not name.lower().endswith(".zip"):
        if PurePosixPath(name).suffix.lower() not in LANGUAGES:
            raise ValueError("请选择支持的源文件或 ZIP。")
        if len(blob) > FILE_LIMIT:
            raise ValueError("单个源文件超过 512 KiB。")
        yield name, blob
        return
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        if len(archive.infolist()) > 1024:
            raise ValueError("压缩包条目超过 1024 个。")
        manifests = []
        seen = set()
        total = 0
        for entry in archive.infolist():
            path = archive_path(entry, name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or ":" in str(path)
                or len(str(path)) > 240
                or stat.S_ISLNK(entry.external_attr >> 16)
                or entry.flag_bits & 1
                or any(not char.isprintable() for char in entry.orig_filename)
            ):
                raise ValueError("压缩包包含无效路径、链接或加密文件。")
            if entry.is_dir() or EXCLUDED.intersection(part.lower() for part in path.parts):
                continue
            if path.suffix.lower() not in LANGUAGES:
                if hints is not None:
                    manifests.append((path, entry))
                continue
            if str(path) in seen:
                raise ValueError("压缩包中有重复源码路径。")
            seen.add(str(path))
            total += entry.file_size
            if entry.file_size > FILE_LIMIT or total > 4 * 1024 * 1024 or len(seen) > 256:
                raise ValueError("每份材料限 256 个源码文件，合计 4 MiB，单文件 512 KiB。")
            if entry.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise ValueError("请使用标准 ZIP 存储或 Deflate 压缩。")
            yield str(path), archive.read(entry)
        if hints is not None:
            hints.update(compat.declarations(archive, manifests))


def lexical_tokens(text, python):
    pattern = (
        (r"\#[^\n]*|" if python else r"//[^\n]*|/\*[\s\S]*?\*/|")
        + r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`|\w+|==|!=|<=|>=|->|=>|::|&&|\|\||[^\s]"""
    )
    keywords = {
        "def",
        "fn",
        "func",
        "function",
        "return",
        "if",
        "elif",
        "else",
        "for",
        "while",
        "try",
        "catch",
        "except",
        "throw",
        "raise",
        "class",
        "new",
        "public",
        "private",
        "static",
        "void",
        "int",
        "float",
        "bool",
        "switch",
        "case",
        "break",
        "continue",
        "let",
        "var",
        "const",
        "import",
        "from",
        "async",
        "await",
        "in",
        "and",
        "or",
        "not",
        "yield",
        "match",
        "struct",
        "interface",
        "package",
    }
    tokens = []
    for match in re.finditer(pattern, text):
        value = match.group()
        if value.startswith(("#", "//", "/*")):
            continue
        if value[0] in "'\"`":
            value = "STR"
        elif value[0].isdigit():
            value = "NUM"
        elif value.isidentifier() and value not in keywords:
            value = "ID"
        tokens.append((value, match.start()))
    return tokens


def file_fingerprints(engine, text, config, language):
    """Use OS token offsets before its function-level head/tail sampling."""
    tokens = (
        engine._normalised_token_positions(text)
        if engine and language in {"C", "C++", "C/C++ header", "Rust"}
        else lexical_tokens(text, language == "Python")
    )
    width = config.fingerprint_window
    locations = {}
    for start in range(len(tokens) - width + 1):
        window = " ".join(token for token, _ in tokens[start : start + width])
        key = hashlib.sha1(window.encode()).hexdigest()[:16]
        if key not in locations:
            locations[key] = 1 + text.count("\n", 0, tokens[start][1])
            if len(locations) == config.max_file_fingerprints:
                break
    return locations


def walk(root):
    stack = [root]
    while stack:
        node = stack.pop()
        if node.type not in {"comment", "line_comment", "block_comment"}:
            yield node
            stack.extend(reversed(node.children))


IR_NODES = {
    "if_statement": "if",
    "if_expression": "if",
    "else_clause": "else",
    "elif_clause": "elif",
    "while_statement": "while",
    "while_expression": "while",
    "for_statement": "for",
    "for_expression": "for",
    "for_in_statement": "for",
    "enhanced_for_statement": "for",
    "return_statement": "return",
    "return_expression": "return",
    "call_expression": "call",
    "call": "call",
    "method_invocation": "call",
    "invocation_expression": "call",
    "throw_statement": "throw",
    "raise_statement": "throw",
    "break_statement": "break",
    "continue_statement": "continue",
    "true": "bool",
    "false": "bool",
    "null": "null",
    "none": "null",
    "nil": "null",
    "null_literal": "null",
    "binary_expression": "binary",
    "binary_operator": "binary",
    "comparison_operator": "binary",
    "boolean_operator": "binary",
    "assignment_expression": "assign",
    "assignment": "assign",
    "variable_declarator": "assign",
    "init_declarator": "assign",
    "identifier": "id",
    "field_identifier": "id",
    "property_identifier": "id",
    "string": "str",
    "string_literal": "str",
    "number": "num",
    "number_literal": "num",
    "integer": "num",
    "integer_literal": "num",
    "decimal_integer_literal": "num",
    "int_literal": "num",
    "float": "num",
    "float_literal": "num",
    "unary_expression": "unary",
    "unary_operator": "unary",
}
IR_OPERATORS = {"===": "==", "!==": "!=", "and": "&&", "or": "||", "not": "!"}


def intermediate(body, bindings=None):
    """Lower parser-specific nodes into one ordered, nested function representation."""
    stack = [(body, False)]
    while stack:
        node, closing = stack.pop()
        if closing:
            yield ")"
            continue
        if node.type == "condition_clause" and node.text.endswith(b"consteval"):
            yield "!consteval" if node.text.startswith(b"!") else "consteval"
            continue
        tag = IR_NODES.get(node.type)
        if node.type in {"comment", "line_comment", "block_comment", "type_annotation"}:
            continue
        if (
            node.type
            in {
                "+",
                "-",
                "*",
                "/",
                "%",
                "//",
                "**",
                "==",
                "!=",
                "<",
                ">",
                ">=",
                "<=",
                "&&",
                "||",
                "!",
                "&",
                "|",
                "^",
                "<<",
                ">>",
            }
            or node.type in IR_OPERATORS
        ):
            yield IR_OPERATORS.get(node.type, node.type)
            continue
        if tag:
            if bindings is not None and tag == "id":
                yield bindings.setdefault(node.text, f"v{len(bindings)}")
                continue
            if bindings is not None and tag in {"num", "str"}:
                yield tag + hashlib.sha256(node.text).hexdigest()
                continue
            yield tag
            if tag in {"str", "id", "num", "bool", "null"}:
                if tag == "bool":
                    yield node.type
                continue
            stack.append((node, True))
        stack.extend((child, False) for child in reversed(node.children))


def parse_source(path, encoded, detail=None):
    """Select a grammar from the fixed allowlist. Share adapters with all comparison passes."""
    from tree_sitter import Language, Parser

    suffix = PurePosixPath(path).suffix.lower()
    grammar = GRAMMARS[LANGUAGES[suffix]]
    try:
        module = importlib.import_module("tree_sitter_" + grammar)
    except ImportError:
        if suffix != ".h":
            raise
        grammar = "c"
        module = importlib.import_module("tree_sitter_c")
    key = "tsx" if suffix == ".tsx" else grammar
    method = "language_" + key if grammar == "typescript" else "language"
    parser = Parser(Language(getattr(module, method)()))
    tree = dialects.parse(parser, grammar, encoded, detail)
    if tree.root_node.has_error and suffix == ".h" and grammar != "c":
        try:
            alternative = Parser(
                Language(importlib.import_module("tree_sitter_c").language())
            ).parse(encoded)
            if not alternative.root_node.has_error:
                tree = alternative
                key = "c"
        except (ImportError, AttributeError, TypeError, ValueError, OSError):
            pass
    if detail is not None:
        detail["parser"] = key
        if grammar == "cpp":
            masked = detail.pop("_masked", "")
            detail["features"] = compat.cpp_features(masked) if key == "cpp" else []
    return tree


def syntax(path, text, trace, detail):
    encoded = text.encode()
    newlines = [match.start() for match in re.finditer(b"\n", encoded)]
    root = parse_source(path, encoded, detail).root_node
    detail["reason"] = "syntax" if root.has_error else None
    if root.has_error:
        for node in walk(root):
            if node.is_error or node.is_missing:
                line = node.start_point.row + 1
                if line not in detail["error_lines"]:
                    detail["error_lines"].append(line)
                    if len(detail["error_lines"]) == 8:
                        break
    shapes, definitions, graph = {}, [], defaultdict(set)
    for function in walk(root):
        if function.type not in {
            "function_definition",
            "function_item",
            "function_declaration",
            "method_declaration",
            "method_definition",
            "constructor_declaration",
            "arrow_function",
            "function_expression",
        }:
            continue
        if function.has_error:
            continue
        if root.has_error:
            parent = function.parent
            while parent and not parent.is_error:
                parent = parent.parent
            if parent:
                continue
        body = function.child_by_field_name("body")
        name = function.child_by_field_name("name") or function.child_by_field_name("declarator")
        if not name and function.parent and function.parent.type == "variable_declarator":
            name = function.parent.child_by_field_name("name")
        while name and name.type not in {
            "identifier",
            "field_identifier",
            "property_identifier",
            "type_identifier",
        }:
            name = lineage.declarator_child(name)
        if not name or not body or name.end_byte - name.start_byte > 160:
            continue
        caller = name.text.decode()
        definitions.append(caller)
        sequence = list(intermediate(body))
        if function.type == "arrow_function" and body.type != "statement_block":
            sequence = ["return", *sequence, ")"]
        digest = hashlib.sha256(("ir-v1\0" + "\0".join(sequence)).encode())
        loc = [path, bisect_left(newlines, function.start_byte) + 1]
        parameters = lineage.parameters(function)
        strict = list(intermediate(body, parameters.copy()))
        if function.type == "arrow_function" and body.type != "statement_block":
            strict = ["return", *strict, ")"]
        if len(sequence) >= 4:
            key = lineage.signature(strict)
            lineage.add(trace, "variants", key, [digest.hexdigest(), loc])
            if len(sequence) >= 12:
                lineage.add(trace, "strict", key, loc)
            for anchor in sorted(lineage.winnow(sequence)):
                lineage.add(trace, "anchors", anchor, loc)
        for node in walk(body):
            if (
                IR_NODES.get(node.type) in {"if", "while", "for", "return", "assign", "call"}
                and 12 <= node.end_byte - node.start_byte <= 4096
            ):
                block = list(intermediate(node, parameters.copy()))
                if len(block) >= 12:
                    lineage.add(
                        trace,
                        "blocks",
                        lineage.signature(block),
                        [path, bisect_left(newlines, node.start_byte) + 1],
                    )
            if node.type in {
                "call_expression",
                "call",
                "method_invocation",
                "invocation_expression",
            }:
                if node.child_by_field_name("object"):
                    continue
                target = node.child_by_field_name("function") or node.child_by_field_name("name")
                if (
                    target
                    and target.type == "identifier"
                    and target.end_byte - target.start_byte <= 160
                ):
                    graph[caller].add(target.text.decode())
        if len(sequence) >= 4:
            shapes.setdefault(digest.hexdigest(), [*loc, caller])
    calls = {(caller, target) for caller in set(definitions) for target in graph[caller]}
    return shapes, definitions, calls


def analyze(engine, name, blob, parse_tree=True, allow_inventory=False):
    fingerprints, functions, files = {}, set(), {}
    shapes, definitions, calls, skipped = {}, {}, set(), []
    trace = lineage.features()
    line_count = capped = 0
    config = (
        engine.get_analyzer_config()
        if engine
        else SimpleNamespace(fingerprint_window=9, max_file_fingerprints=400)
    )
    languages, by_file, notices = Counter(), {}, []
    rows, hints = [], {}
    for path, content in sources(name, blob, hints):
        if b"\0" in content:
            raise ValueError("源码中包含二进制内容，请提供 UTF-8 文本。")
        text = content.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        files[path] = hashlib.sha256(content).hexdigest()
        line_count += len(text.splitlines())
        language = LANGUAGES[PurePosixPath(path).suffix.lower()]
        languages[language] += 1
        if engine and language in engine.FUNCTION_PATTERNS:
            clean = engine._strip_comments_and_strings(text)
            pattern = engine.FUNCTION_PATTERNS[language]
            # Masked docstrings can contain thousands of whitespace-only lines.
            if language == "Python" and pattern.pattern.startswith(r"(?m)^\s*"):
                pattern = re.compile(
                    pattern.pattern.replace(r"^\s*", r"^[^\S\n]*", 1), pattern.flags
                )
            functions.update(match["name"][:160] for match in pattern.finditer(clean))
        for number, line in enumerate(text.splitlines()[:80], 1):
            match = re.search(r"SPDX-License-Identifier:\s*([A-Za-z0-9.()+ -]{1,100})", line)
            if match and len(notices) < 40:
                notices.append([path, number, match[1].strip()])
        detail = compat.describe(path, language, text)
        detail["reason"] = "disabled"
        try:
            parsed = syntax(path, text, trace, detail) if parse_tree else None
        except (
            ImportError,
            AttributeError,
            TypeError,
            ValueError,
            OSError,
            RuntimeError,
            OverflowError,
        ):
            detail.pop("_masked", None)
            detail["reason"] = "unavailable"
            parsed = None
        if detail["reason"]:
            skipped.append(path)
        if parsed is not None:
            trees, names, edges = parsed
            detail["functions"] = len(names)
            shapes.update(trees)
            functions.update(names)
            calls.update(edges)
            for symbol in names:
                definitions[symbol] = None if symbol in definitions else path
        locations = file_fingerprints(engine, text, config, language)
        if not detail["reason"]:
            detail["mode"] = "full"
        elif detail["functions"]:
            detail["mode"] = "partial"
        else:
            detail["mode"] = "tokens" if locations else "none"
        detail["fingerprints"] = len(locations)
        rows.append(detail)
        by_file[path] = list(locations)
        capped += int(len(locations) >= config.max_file_fingerprints)
        for key, line in locations.items():
            fingerprints.setdefault(key, [path, line])
    if not allow_inventory and (not files or not (fingerprints or shapes)):
        raise ValueError("未提取到有效指纹，请检查源码格式、内容长度或排除目录。")
    modules = set()
    for caller, target in calls:
        first, second = definitions.get(caller), definitions.get(target)
        if first and second and first != second:
            modules.add((first, second))
    return {
        "trace": trace,
        "compatibility": compat.summarize(rows, hints),
        "name": name,
        "sha256": hashlib.sha256(blob).hexdigest(),
        "files": files,
        "lines": line_count,
        "languages": dict(languages),
        "by_file": by_file,
        "notices": notices,
        "inventory": inventory(name, blob),
        "tokenizer": "os" if engine else "local",
        "shapes": shapes,
        "calls": sorted(calls),
        "modules": sorted(modules),
        "skipped": skipped,
        "functions": sorted(functions),
        "fingerprints": fingerprints,
        "capped": capped,
        "window": config.fingerprint_window,
        "limit": config.max_file_fingerprints,
    }


def inventory(name, blob):
    packages, licenses, unread, omitted = set(), [], [], 0
    resources = {}
    resource_budget = 8 * 1024 * 1024
    skipped_resources = 0
    if name.lower().endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(blob)) as archive:
            budget = 1024 * 1024
            for entry in archive.infolist():
                path = archive_path(entry, name)
                if entry.is_dir():
                    continue
                if EXCLUDED.intersection(part.lower() for part in path.parts):
                    omitted += 1
                    continue
                if path.suffix.lower() in LANGUAGES:
                    continue
                key = path.name.lower()
                if path.suffix.lower() in RESOURCES:
                    if (
                        not entry.file_size
                        or entry.file_size > min(2 * 1024 * 1024, resource_budget)
                        or entry.compress_type not in (0, 8)
                        or len(resources) >= 256
                        or str(path) in resources
                    ):
                        skipped_resources += 1
                    else:
                        resource_budget -= entry.file_size
                        resources[str(path)] = hashlib.sha256(archive.read(entry)).hexdigest()
                    continue
                if key.startswith(("license", "copying", "notice")):
                    licenses.append(str(path))
                    continue
                if key not in {
                    "package.json",
                    "requirements.txt",
                    "cargo.toml",
                    "go.mod",
                    "pyproject.toml",
                }:
                    omitted += 1
                    continue
                if entry.file_size > min(budget, 128 * 1024) or entry.compress_type not in (0, 8):
                    unread.append(str(path))
                    continue
                budget -= entry.file_size
                try:
                    text = archive.read(entry).decode("utf-8-sig")
                    if key == "package.json":
                        data = json.loads(text)
                        names = [
                            "npm/" + item
                            for section in (
                                "dependencies",
                                "devDependencies",
                                "peerDependencies",
                                "optionalDependencies",
                            )
                            for item in data.get(section, {})
                        ]
                        if isinstance(data.get("license"), str) and re.fullmatch(
                            r"[\w.+() -]{1,90}", data["license"]
                        ):
                            licenses.append(f"{path} · {data['license']}")
                    elif key == "go.mod":
                        names = [
                            "go/" + item
                            for item in re.findall(r"(?m)^\s*(?:require\s+)?([\w./-]+)\s+v\d", text)
                        ]
                    elif key == "cargo.toml":
                        import tomllib

                        data = tomllib.loads(text)
                        names = [
                            "cargo/" + item
                            for section in (
                                "dependencies",
                                "dev-dependencies",
                                "build-dependencies",
                            )
                            for item in data.get(section, {})
                        ]
                    else:
                        lines = text.splitlines()
                        if key == "pyproject.toml":
                            import tomllib

                            lines = tomllib.loads(text).get("project", {}).get("dependencies", [])
                        names = [
                            "pypi/" + re.sub(r"[-_.]+", "-", match[1].lower())
                            for line in lines
                            if (match := re.match(r"^\s*([\w.-]+)(?=\s|[<>=!~;\[]|$)", line))
                            and not match[1].startswith("-")
                        ]
                    packages.update(
                        item for item in names if re.fullmatch(r"[\w./@+-]{1,140}", item)
                    )
                except (
                    ImportError,
                    AttributeError,
                    TypeError,
                    ValueError,
                    RecursionError,
                    zipfile.BadZipFile,
                ):
                    unread.append(str(path))
    return {
        "packages": sorted(packages)[:1000],
        "truncated": len(packages) > 1000,
        "licenses": licenses[:40],
        "unread": unread[:20],
        "omitted": omitted,
        "resources": resources,
        "skipped_resources": skipped_resources,
    }


if __name__ == "__main__":
    sys.path.append(str(Path(__file__).resolve().parents[3] / ".local-tools" / "software-parsers"))
    sys.path.insert(0, sys.argv[1])
    analyzer = None
    if (Path(sys.argv[1]) / "os_compare_agent" / "analyzer.py").is_file():
        try:
            from os_compare_agent import analyzer
        except ImportError:
            analyzer = None
    try:
        result = analyze(
            analyzer,
            sys.argv[2],
            sys.stdin.buffer.read(),
            "--without-trees" not in sys.argv[3:],
            "--inventory" in sys.argv[3:],
        )
    except UnicodeError:
        result = {"error": "源码解码失败，请使用 UTF-8 编码。"}
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError):
        result = {"error": "无法读取 ZIP，请检查压缩包完整性。"}
    except ValueError as error:
        result = {"error": str(error)}
    print(json.dumps(result, ensure_ascii=True))
