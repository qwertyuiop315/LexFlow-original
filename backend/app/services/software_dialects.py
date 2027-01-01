"""Bounded dialect adapters for pinned grammars. No user modules, compiler or build tools.

A compatibility tree is accepted only when all edits land on the expected production
and the entire new tree is clean. Tree-sitter retains a view of the equal-length
input buffer. Restore the original before exposing any node text to consumers.
"""

import ast
import re
from bisect import bisect_left

VERSION = "dialects-v1"
LIMIT = 128
_CPP_IF = re.compile(
    rb"\bif\s+(?P<neg>!\s*)?(?P<kw>consteval)\s*\{|\bif(?P<adj>!\s*)consteval\s*\{"
)
_CPP_THIS = re.compile(rb"\(\s*(?P<kw>this)\s+(?=[A-Za-z_])")


def nodes(root):
    stack = [root]
    while stack:
        n = stack.pop()
        yield n
        if n.type not in (
            "comment",
            "string_literal",
            "raw_string_literal",
            "char_literal",
            "string",
            "concatenated_string",
            "preproc_arg",
        ):
            stack.extend(reversed(n.named_children))


def strip_literals(root, data):
    masked = bytearray(data)
    for n in nodes(root):
        if n.type in (
            "comment",
            "string_literal",
            "raw_string_literal",
            "char_literal",
            "preproc_arg",
        ):
            masked[n.start_byte : n.end_byte] = re.sub(
                rb"[^\n]", b" ", data[n.start_byte : n.end_byte]
            )
    return masked


def ancestor(n, types):
    while n is not None and n.type not in types:
        n = n.parent
    return n


def _cpp_edits(clean):
    for match in _CPP_IF.finditer(clean):
        neg = match["neg"] or match["adj"]
        keyword = match.end() - 1
        while clean[keyword - 1] in b" \t\r\n\f\v":
            keyword -= 1
        start = keyword - 9
        # A new condition node spans exactly the original keyword, including negation.
        if neg:
            start -= len(neg)
            value = b"(" + neg[1:] + b"!0000000)"
        else:
            value = b"(0000000)"
        yield start, value, "if_consteval"
    for match in _CPP_THIS.finditer(clean):
        yield match.start("kw"), b"    ", "explicit_object"


def _cpp_valid(root, offset, kind):
    n = root.descendant_for_byte_range(offset, offset + 1)
    if kind == "if_consteval":
        stmt = ancestor(n, {"if_statement"})
        if not stmt:
            return False
        cond = stmt.child_by_field_name("condition")
        arm = stmt.child_by_field_name("consequence")
        other = stmt.child_by_field_name("alternative")
        return bool(
            cond
            and cond.start_byte == offset
            and arm
            and arm.type == "compound_statement"
            and (not other or other.named_children[-1].type == "compound_statement")
        )
    params = ancestor(n, {"parameter_list"})
    if not params or not params.named_children:
        return False
    first = next((arg for arg in params.named_children if arg.type != "comment"), None)
    if not first or first.type != "parameter_declaration" or first.start_byte <= offset:
        return False
    owner = ancestor(
        params, {"function_definition", "lambda_expression", "field_declaration", "declaration"}
    )
    if not owner:
        return False
    if owner.type == "lambda_expression":
        return True
    if owner.type == "declaration":
        return False
    declarator = owner.child_by_field_name("declarator")
    if not declarator or not declarator.start_byte <= params.start_byte < declarator.end_byte:
        return False
    if any(c.type == "storage_class_specifier" and c.text == b"static" for c in owner.children):
        return False
    if any(c.type in {"type_qualifier", "ref_qualifier"} for c in params.parent.children):
        return False
    name = params.parent.child_by_field_name("declarator")
    enclosing = ancestor(
        owner.parent, {"field_declaration_list", "compound_statement", "translation_unit"}
    )
    return bool(
        name
        and (
            name.type == "qualified_identifier"
            or (enclosing and enclosing.type == "field_declaration_list")
        )
    )


def _type_expr(value):
    # Intentionally small subset of Python typing expressions. Anything else stays partial.
    if not value.strip():
        return False
    try:
        expr = ast.parse(value.strip().decode(), mode="eval")
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        return False
    allowed = (
        ast.Expression,
        ast.Name,
        ast.Attribute,
        ast.Subscript,
        ast.Tuple,
        ast.List,
        ast.BinOp,
        ast.BitOr,
        ast.Load,
        ast.Constant,
    )
    return all(
        isinstance(n, allowed) and (not isinstance(n, ast.BinOp) or isinstance(n.op, ast.BitOr))
        for n in ast.walk(expr)
    )


def _defaults(node):
    if node.end_byte - node.start_byte > 1024:
        return []
    data = node.text
    if b"=" not in data or b"\n" in data or b"#" in data or not data.endswith(b"]"):
        return []
    # Split only at top-level commas. Never discard invalid or ambiguous syntax.
    if re.search(rb"""[^\w\[\],.:= |\t]""", data):
        return []
    depth = 0
    left = 1
    changes = []
    names = set()
    for i, c in enumerate(data[1:], 1):
        if c == 91:
            depth += 1
        elif c == 93:
            depth -= 1
        if (depth == 0 and c == 44) or (depth == -1 and i == len(data) - 1):
            field = data[left:i].strip()
            if not field and i == len(data) - 1:
                break
            name, equals, value = field.partition(b"=")
            key, colon, bound = name.partition(b":")
            key = key.strip()
            if (
                not re.fullmatch(rb"[A-Za-z_]\w*", key)
                or key in names
                or (colon and not _type_expr(bound))
            ):
                return []
            names.add(key)
            if equals:
                if not _type_expr(value):
                    return []
                start = data.index(b"=", left, i)
                changes.append((node.start_byte + start, b" " * (i - start), "type_default"))
            elif changes:
                return []
            left = i + 1
    return changes if depth == -1 else []


def _python_edits(root):
    for n in nodes(root):
        if n.type != "type_parameter" or not n.has_error:
            continue
        if (
            n.parent.type in ("class_definition", "function_definition")
            and n.parent.child_by_field_name("type_parameters") == n
        ):
            yield from _defaults(n)
        elif n.parent.type == "generic_type" and n.parent.parent.type == "type":
            alias = n.parent.parent.parent
            if (
                alias
                and alias.type == "type_alias_statement"
                and alias.child_by_field_name("left") == n.parent.parent
            ):
                yield from _defaults(n)


def _python_features(root):
    hints = set()
    modern = {
        "print_statement": "Python 2 · print",
        "exec_statement": "Python 2 · exec",
        "named_expression": "Python 3.8+ · 赋值表达式",
        "match_statement": "Python 3.10+ · match",
        "type_alias_statement": "Python 3.12+ · 类型别名",
    }
    for n in nodes(root):
        if n.type in modern:
            hints.add(modern[n.type])
        if n.type in ("class_definition", "function_definition"):
            if n.children[0].type == "async":
                hints.add("Python 3.5+ · async def")
            if n.child_by_field_name("type_parameters"):
                hints.add("Python 3.12+ · 泛型参数")
        if n.type == "string" and n.children:
            prefix = n.children[0].text[:3].lower()
            if prefix.startswith((b"t", b"rt")):
                hints.add("Python 3.14+ · 模板字符串")
            if prefix.startswith((b"f", b"rf")):
                hints.add("Python 3.6+ · 格式字符串")
        if n.type == "integer" and n.text.endswith((b"L", b"l")):
            hints.add("Python 2 · 长整数")
        if n.type == "except_clause":
            if len(n.children) > 1 and n.children[1].type == "*":
                hints.add("Python 3.11+ · 异常组")
            if len(n.children_by_field_name("value")) > 1:
                hints.add("Python 2 或 3.14+ · 逗号异常子句（含义可能不同）")
    return sorted(hints)


def parse(parser, grammar, data, detail=None):
    """Return the native tree, or one validated projection, never execute the source."""
    original = parser.parse(data)
    root = original.root_node
    if grammar not in ("python", "cpp"):
        return original
    if detail is None and not root.has_error:
        return original
    if grammar == "python":
        if detail is not None:
            detail["features"] = _python_features(root)
        changes = _python_edits(root)
    else:
        clean = strip_literals(root, data)
        if detail is not None:
            detail["_masked"] = clean.decode("utf8")
        changes = _cpp_edits(clean)
    if not root.has_error:
        return original
    edits = []
    for edit in changes:
        if len(edits) >= LIMIT:
            return original
        edits.append(edit)
    if not edits:
        return original
    view = bytearray(data)
    for start, replacement, _ in edits:
        stop = start + len(replacement)
        if grammar == "cpp" and clean[start:stop] != data[start:stop]:
            return original
        view[start:stop] = replacement
    projected = parser.parse(view)
    candidate = projected.root_node
    if candidate.has_error:
        return original
    for start, _, kind in edits:
        if grammar == "cpp":
            if not _cpp_valid(candidate, start, kind):
                return original
        else:
            node = candidate.descendant_for_byte_range(start, start + 1)
            if not ancestor(node, {"type_parameter"}):
                return original
    view[:] = data
    if candidate.text != data[candidate.start_byte : candidate.end_byte]:
        return original
    if detail is not None:
        lines = [m.start() for m in re.finditer(b"\n", data)]
        detail["adaptations"] = [
            {"kind": kind, "line": bisect_left(lines, offset) + 1}
            for offset, _, kind in sorted(edits)
        ]
        if grammar == "python":
            detail["features"] = sorted({*_python_features(candidate), "Python 3.13+ · 泛型默认值"})
    return projected
