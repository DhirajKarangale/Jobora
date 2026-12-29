"""Zero-dependency JSON Schema Draft 2020-12 subset validator for `profile/schemas/*.schema.json`."""

from __future__ import annotations

import re
from typing import Any, Dict, List


def _matches_type(value: Any, expected: Any) -> bool:
    types = expected if isinstance(expected, list) else [expected]
    for t in types:
        if t == "null" and value is None:
            return True
        if t == "boolean" and isinstance(value, bool):
            return True
        if t == "integer" and isinstance(value, int) and not isinstance(value, bool):
            return True
        if t == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
            return True
        if t == "string" and isinstance(value, str):
            return True
        if t == "array" and isinstance(value, list):
            return True
        if t == "object" and isinstance(value, dict):
            return True
    return False


def _resolve_local_ref(root_schema: Dict[str, Any], ref: str) -> Dict[str, Any]:
    if not ref.startswith("#/"):
        raise ValueError(f"Unsupported external schema $ref: {ref}")
    cur: Any = root_schema
    for part in ref[2:].split("/"):
        cur = cur[part]
    return cur


def _validate(value: Any, schema: Dict[str, Any], root: Dict[str, Any], path: str, errors: List[str]) -> None:
    if "$ref" in schema:
        _validate(value, _resolve_local_ref(root, schema["$ref"]), root, path, errors)
        return

    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {value!r}")
        return

    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: value {value!r} not in enum {schema['enum']}")
        return

    if "type" in schema and not _matches_type(value, schema["type"]):
        errors.append(f"{path}: expected type {schema['type']}, got {type(value).__name__}")
        return

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{path}: length {len(value)} < minLength {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: length {len(value)} > maxLength {schema['maxLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: value {value!r} does not match pattern {schema['pattern']!r}")
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: value {value} < minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: value {value} > maximum {schema['maximum']}")
    elif isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{path}: len {len(value)} < minItems {schema['minItems']}")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{path}: len {len(value)} > maxItems {schema['maxItems']}")
        if "items" in schema and isinstance(schema["items"], dict):
            for idx, item in enumerate(value):
                _validate(item, schema["items"], root, f"{path}[{idx}]", errors)
    elif isinstance(value, dict):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            errors.append(f"{path}: {len(value)} keys < minProperties {schema['minProperties']}")
        for req_key in schema.get("required") or ():
            if req_key not in value:
                errors.append(f"{path}: missing required key '{req_key}'")
        props = schema.get("properties") or {}
        addl = schema.get("additionalProperties", True)
        for k, v in value.items():
            sub_path = f"{path}.{k}"
            if k in props:
                _validate(v, props[k], root, sub_path, errors)
            elif addl is False:
                errors.append(f"{path}: unexpected additionalProperty '{k}'")
            elif isinstance(addl, dict):
                _validate(v, addl, root, sub_path, errors)


def validate_against_schema(data: Any, schema: Dict[str, Any], label: str = "$") -> List[str]:
    errors: List[str] = []
    _validate(data, schema, schema, label, errors)
    return errors
