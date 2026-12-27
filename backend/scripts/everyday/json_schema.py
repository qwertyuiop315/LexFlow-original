"""按 schema/ 里的约定检查 JSON 文件。

项目没有装 jsonschema，这里只实现用到的关键字；遇到不认识的直接报错，不会漏查。
"""

from __future__ import annotations

import json
import re
from typing import Any

JSON_TYPES = {"object": dict, "array": list, "string": str, "null": type(None)}
NUMBERS = {"integer": int, "number": (int, float)}
# 关键字：（适用的类型，怎样算符合，不符合时怎么说）
KEYWORDS: dict[str, tuple[Any, Any, str]] = {
    "enum": (object, lambda value, allowed: value in allowed, "只能是 {0} 之一"),
    "const": (object, lambda value, only: value == only, "只能是 {0}"),
    "pattern": (str, lambda value, regex: re.search(regex, value, re.ASCII), "写法不符合 {0}"),
    "minLength": (str, lambda value, least: len(value) >= least, "太短，至少 {0} 个字"),
    "maxLength": (str, lambda value, most: len(value) <= most, "太长，最多 {0} 个字"),
    "minItems": (list, lambda value, least: len(value) >= least, "太少，至少 {0} 项"),
    "maxItems": (list, lambda value, most: len(value) <= most, "太多，最多 {0} 项"),
    "uniqueItems": (
        list,
        lambda value, _: len(set(map(json.dumps, value))) == len(value),
        "有重复",
    ),
    "minimum": ((int, float), lambda value, least: value >= least, "不能小于 {0}"),
    "maximum": ((int, float), lambda value, most: value <= most, "不能大于 {0}"),
    "minProperties": (dict, lambda value, least: len(value) >= least, "至少写 {0} 项"),
}
STRUCTURE = {"$ref", "type", "required", "properties", "additionalProperties", "items", "oneOf"}
ANNOTATIONS = {"$schema", "$defs", "title", "description"}


class SchemaError(ValueError):
    """schema 本身用了这里不支持的关键字。"""


def _is_type(value: Any, name: str) -> bool:
    if name in NUMBERS:
        return isinstance(value, NUMBERS[name]) and not isinstance(value, bool)
    return isinstance(value, JSON_TYPES[name])


def item_name(item: Any, index: int) -> str:
    """报错时用 id 指明是哪一项，比第几项好找。"""
    return str(item.get("id", index)) if isinstance(item, dict) else str(index)


def schema_problems(value: Any, schema: dict, path: str, root: dict | None = None) -> list[str]:
    root = root or schema
    if unknown := schema.keys() - KEYWORDS.keys() - STRUCTURE - ANNOTATIONS:
        raise SchemaError(f"schema 里有不支持的关键字：{sorted(unknown)}")
    found: list[str] = []
    if "$ref" in schema:
        target = root["$defs"][schema["$ref"].removeprefix("#/$defs/")]
        found += schema_problems(value, target, path, root)
    if "oneOf" in schema:
        branches = [schema_problems(value, branch, path, root) for branch in schema["oneOf"]]
        if sum(not branch for branch in branches) != 1:
            found += min(branches, key=len) or [f"{path}：同时符合几种写法，分不清是哪一种"]
    kinds = schema.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(_is_type(value, kind) for kind in kinds):
        return [*found, f"{path}：类型应当是 {'、'.join(kinds)}"]
    for keyword, (applies, fits, message) in KEYWORDS.items():
        if keyword in schema and isinstance(value, applies) and not fits(value, schema[keyword]):
            found.append(f"{path}：{message.format(schema[keyword])}")
    if isinstance(value, dict):
        found += _object_problems(value, schema, path, root)
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            where = f"{path}/{item_name(item, index)}"
            found += schema_problems(item, schema["items"], where, root)
    return found


def _object_problems(value: dict, schema: dict, path: str, root: dict) -> list[str]:
    fields = schema.get("properties", {})
    found = [f"{path}：缺少 {name}" for name in schema.get("required", []) if name not in value]
    for name, item in value.items():
        if name in fields:
            found += schema_problems(item, fields[name], f"{path}/{name}", root)
        elif schema.get("additionalProperties") is False:
            found.append(f"{path}：多了没有约定的 {name}")
    return found
