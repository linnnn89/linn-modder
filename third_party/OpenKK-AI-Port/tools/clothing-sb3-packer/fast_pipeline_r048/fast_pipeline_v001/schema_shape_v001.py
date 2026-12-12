from __future__ import annotations

from typing import Any


class SchemaShapeError(ValueError):
    pass


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    reference = schema.get("$ref")
    if reference is None:
        return schema
    if not isinstance(reference, str) or not reference.startswith("#/"):
        raise SchemaShapeError(f"Unsupported public-schema reference: {reference!r}")
    value: Any = root
    for token in reference[2:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if not isinstance(value, dict) or token not in value:
            raise SchemaShapeError(f"Broken public-schema reference: {reference}")
        value = value[token]
    if not isinstance(value, dict):
        raise SchemaShapeError(f"Public-schema reference is not an object: {reference}")
    return value


def _selector_matches(value: Any, schema: dict[str, Any], root: dict[str, Any]) -> bool:
    schema = _resolve(schema, root)
    if "const" in schema and value != schema["const"]:
        return False
    if "enum" in schema and value not in schema["enum"]:
        return False
    required = schema.get("required", [])
    if isinstance(value, dict) and isinstance(required, list) and any(key not in value for key in required):
        return False
    properties = schema.get("properties", {})
    if isinstance(value, dict) and isinstance(properties, dict):
        for key, child_schema in properties.items():
            if key in value and isinstance(child_schema, dict):
                resolved = _resolve(child_schema, root)
                if "const" in resolved and value[key] != resolved["const"]:
                    return False
                if "enum" in resolved and value[key] not in resolved["enum"]:
                    return False
    return True


def _check(value: Any, schema: dict[str, Any], root: dict[str, Any], path: str) -> None:
    schema = _resolve(schema, root)

    for branch in schema.get("allOf", []):
        if isinstance(branch, dict):
            _check(value, branch, root, path)

    for keyword in ("oneOf", "anyOf"):
        branches = schema.get(keyword)
        if not isinstance(branches, list):
            continue
        matching = [
            branch
            for branch in branches
            if isinstance(branch, dict) and _selector_matches(value, branch, root)
        ]
        if matching:
            # Discriminated object unions in the public schemas select one
            # branch by const/required fields. Primitive unions carry no
            # additional object shape to enforce.
            _check(value, matching[0], root, path)

    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if not isinstance(properties, dict):
            properties = {}
        if schema.get("additionalProperties") is False:
            unknown = sorted(set(value) - set(properties))
            if unknown:
                raise SchemaShapeError(
                    f"Public schema forbids unknown properties at {path}: {unknown}"
                )
        for key, child in properties.items():
            if key in value and isinstance(child, dict):
                _check(value[key], child, root, f"{path}.{key}")
        return

    if isinstance(value, list):
        prefix = schema.get("prefixItems")
        if isinstance(prefix, list):
            for index, child in enumerate(prefix[: len(value)]):
                if isinstance(child, dict):
                    _check(value[index], child, root, f"{path}[{index}]")
        items = schema.get("items")
        start = len(prefix) if isinstance(prefix, list) else 0
        if isinstance(items, dict):
            for index in range(start, len(value)):
                _check(value[index], items, root, f"{path}[{index}]")


def enforce_no_unknown_properties(
    value: Any, schema: dict[str, Any], *, label: str,
) -> None:
    """Enforce every ``additionalProperties: false`` boundary in a public schema.

    Runtime semantic and filesystem validation remains owned by the contract
    loader. This closes the schema/loader drift where misspelled or future
    undeclared fields were previously ignored.
    """

    if not isinstance(schema, dict):
        raise SchemaShapeError(f"Public schema root must be an object: {label}")
    _check(value, schema, schema, label)
