"""Isolated optional pass. Input is always parsed as data, never imported."""

import hashlib
import importlib
import json
import re
import sys
from bisect import bisect_left
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.append(str(HERE.parents[3] / ".local-tools" / "software-parsers"))
from software_lineage import parameters
from software_p0.flow import record
from software_p0.library import INDEX, fragments
from software_worker import GRAMMARS, LANGUAGES, sources, walk


def parse(path, content, result):
    from tree_sitter import Language, Parser

    suffix = Path(path).suffix.lower()
    grammar = GRAMMARS[LANGUAGES[suffix]]
    module = importlib.import_module("tree_sitter_" + grammar)
    get_language = (
        "language_tsx"
        if suffix == ".tsx"
        else "language_typescript"
        if grammar == "typescript"
        else "language"
    )
    root = Parser(Language(getattr(module, get_language)())).parse(content).root_node
    if root.has_error:
        raise ValueError
    lines = [m.start() for m in re.finditer(b"\n", content)]
    for fn in walk(root):
        if fn.type not in (
            "function_definition",
            "function_item",
            "function_declaration",
            "method_declaration",
            "method_definition",
            "constructor_declaration",
            "arrow_function",
            "function_expression",
        ):
            continue
        body = fn.child_by_field_name("body")
        if body:
            record(result, body, parameters(fn), walk, path, bisect_left(lines, fn.start_byte) + 1)


def scan(name, data):
    library = json.loads(INDEX.read_bytes())
    known = {item["sha256"]: i for i, item in enumerate(library)}
    result = {
        "cfg": {},
        "dfg": {},
        "count": 0,
        "skipped": 0,
        "files_skipped": 0,
        "excluded": [],
        "matches": [],
        "js": 0,
    }
    for path, content in sources(name, data):
        normalized = content.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        if Path(path).suffix.lower() in (".js", ".jsx", ".mjs"):
            result["js"] += 1
            digest = hashlib.sha256(content).hexdigest()
            if digest in known:
                result["excluded"].append([path, known[digest]])
                continue
            keys = set(fragments(normalized))
            for i, item in enumerate(library):
                shared = len(keys.intersection(item["keys"]))
                if (
                    shared >= 4
                    and shared >= len(item["keys"]) * 0.5
                    and len(result["matches"]) < 40
                ):
                    result["matches"].append([path, i, shared])
        try:
            parse(path, normalized.encode(), result)
        except (ImportError, AttributeError, ValueError, TypeError, RecursionError, OSError):
            result["files_skipped"] += 1
    return result


if __name__ == "__main__":
    print(json.dumps(scan(sys.argv[1], sys.stdin.buffer.read()), ensure_ascii=True))
