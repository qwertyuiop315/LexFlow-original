from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from ..errors import PROVIDER_INVALID_RESPONSE, LegalReasoningRuntimeError
from ..schemas import ContractReasoningCandidate

CONTRACT_REASONING_JSON_SCHEMA = ContractReasoningCandidate.model_json_schema()


def validate_structured_candidate(
    value: str | bytes | dict[str, Any],
) -> ContractReasoningCandidate:
    """Apply JSON decoding, JSON Schema, then Pydantic in that order."""

    try:
        if isinstance(value, bytes):
            payload = json.loads(value.decode("utf-8"))
        elif isinstance(value, str):
            payload = json.loads(value)
        else:
            payload = value
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Reasoning provider returned non-JSON content.",
            details={"validation_stage": "json_decode", "error_type": type(error).__name__},
        ) from error

    try:
        _validate_json_schema(
            payload, CONTRACT_REASONING_JSON_SCHEMA, CONTRACT_REASONING_JSON_SCHEMA, path="$"
        )
    except _JsonSchemaError as error:
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Reasoning provider output failed JSON Schema validation.",
            details={
                "validation_stage": "json_schema",
                "path": error.path,
                "rule": error.rule,
            },
        ) from error

    try:
        return ContractReasoningCandidate.model_validate(payload)
    except ValidationError as error:
        raise LegalReasoningRuntimeError(
            PROVIDER_INVALID_RESPONSE,
            "Reasoning provider output failed Pydantic validation.",
            details={
                "validation_stage": "pydantic",
                "error_count": error.error_count(),
            },
        ) from error


class _JsonSchemaError(ValueError):
    def __init__(self, path: str, rule: str) -> None:
        super().__init__(f"{path}: {rule}")
        self.path = path
        self.rule = rule


def _validate_json_schema(
    value: Any, schema: dict[str, Any], root: dict[str, Any], *, path: str
) -> None:
    """Validate the JSON Schema subset emitted by this Pydantic model.

    The validator deliberately fails closed on unsupported composition keywords
    so schema evolution cannot silently weaken the provider boundary.
    """

    if "$ref" in schema:
        reference = schema["$ref"]
        if not isinstance(reference, str) or not reference.startswith("#/"):
            raise _JsonSchemaError(path, "unsupported_reference")
        target: Any = root
        for part in reference[2:].split("/"):
            if not isinstance(target, dict) or part not in target:
                raise _JsonSchemaError(path, "unknown_reference")
            target = target[part]
        if not isinstance(target, dict):
            raise _JsonSchemaError(path, "invalid_reference_target")
        _validate_json_schema(value, target, root, path=path)
        return

    for unsupported in ("allOf", "oneOf", "not", "if", "then", "else"):
        if unsupported in schema:
            raise _JsonSchemaError(path, f"unsupported_keyword:{unsupported}")

    if "anyOf" in schema:
        branches = schema["anyOf"]
        if not isinstance(branches, list):
            raise _JsonSchemaError(path, "invalid_anyOf")
        for branch in branches:
            try:
                _validate_json_schema(value, branch, root, path=path)
                break
            except _JsonSchemaError:
                continue
        else:
            raise _JsonSchemaError(path, "anyOf")

    if "const" in schema and value != schema["const"]:
        raise _JsonSchemaError(path, "const")
    if "enum" in schema and value not in schema["enum"]:
        raise _JsonSchemaError(path, "enum")

    schema_type = schema.get("type")
    if schema_type == "object":
        if not isinstance(value, dict):
            raise _JsonSchemaError(path, "type:object")
        properties = schema.get("properties", {})
        required = schema.get("required", [])
        for name in required:
            if name not in value:
                raise _JsonSchemaError(f"{path}.{name}", "required")
        if schema.get("additionalProperties") is False:
            extras = set(value) - set(properties)
            if extras:
                raise _JsonSchemaError(f"{path}.{sorted(extras)[0]}", "additionalProperties")
        for name, item in value.items():
            if name in properties:
                _validate_json_schema(item, properties[name], root, path=f"{path}.{name}")
    elif schema_type == "array":
        if not isinstance(value, list):
            raise _JsonSchemaError(path, "type:array")
        if len(value) < int(schema.get("minItems", 0)):
            raise _JsonSchemaError(path, "minItems")
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            raise _JsonSchemaError(path, "maxItems")
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                _validate_json_schema(item, item_schema, root, path=f"{path}[{index}]")
    elif schema_type == "string":
        if not isinstance(value, str):
            raise _JsonSchemaError(path, "type:string")
        if len(value) < int(schema.get("minLength", 0)):
            raise _JsonSchemaError(path, "minLength")
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            raise _JsonSchemaError(path, "maxLength")
    elif schema_type == "integer":
        if isinstance(value, bool) or not isinstance(value, int):
            raise _JsonSchemaError(path, "type:integer")
        _validate_number(value, schema, path)
    elif schema_type == "number":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _JsonSchemaError(path, "type:number")
        _validate_number(value, schema, path)
    elif schema_type == "boolean":
        if not isinstance(value, bool):
            raise _JsonSchemaError(path, "type:boolean")
    elif schema_type == "null":
        if value is not None:
            raise _JsonSchemaError(path, "type:null")
    elif schema_type is not None:
        raise _JsonSchemaError(path, f"unsupported_type:{schema_type}")


def _validate_number(value: int | float, schema: dict[str, Any], path: str) -> None:
    if "minimum" in schema and value < schema["minimum"]:
        raise _JsonSchemaError(path, "minimum")
    if "maximum" in schema and value > schema["maximum"]:
        raise _JsonSchemaError(path, "maximum")
    if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
        raise _JsonSchemaError(path, "exclusiveMinimum")
    if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
        raise _JsonSchemaError(path, "exclusiveMaximum")
