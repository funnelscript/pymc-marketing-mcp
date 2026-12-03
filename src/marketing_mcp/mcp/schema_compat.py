"""JSON Schema normalization for strict and OpenAI-compatible MCP tool clients."""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any

_MAX_SCHEMA_DEPTH = 16


def humanize_tool_name(name: str) -> str:
    """Convert a snake_case tool identifier into a human-readable title."""
    return " ".join(part.capitalize() for part in name.split("_") if part)


def _collapse_nullable_union(branches: list[Any]) -> str | None:
    if len(branches) != 2 or not all(isinstance(b, dict) for b in branches):
        return None
    types = [b.get("type") for b in branches]
    if "null" not in types:
        return None
    non_null = next((t for t in types if t != "null"), None)
    return non_null if isinstance(non_null, str) else None


def _coerce_integer_type(node: dict[str, Any]) -> None:
    t = node.get("type")
    if t == "integer":
        node["type"] = "number"
        node.setdefault("multipleOf", 1)
    elif isinstance(t, list):
        cleaned = ["number" if x == "integer" else x for x in t if x != "null"]
        node["type"] = cleaned[0] if len(cleaned) == 1 else (cleaned or ["object"])
        if "integer" in t or "number" in cleaned:
            node.setdefault("multipleOf", 1)

    vals = node.get("enum")
    if isinstance(vals, list) and vals and all(isinstance(v, int) and not isinstance(v, bool) for v in vals):
        node.setdefault("type", "number")
        node.setdefault("multipleOf", 1)


def _walk_schema(node: Any, *, openai_compatible: bool, depth: int) -> Any:
    if depth > _MAX_SCHEMA_DEPTH or not isinstance(node, dict):
        return node

    if openai_compatible:
        _coerce_integer_type(node)

    for union_key in ("oneOf", "anyOf"):
        branches = node.get(union_key)
        if not isinstance(branches, list):
            continue
        collapsed_type = _collapse_nullable_union(branches)
        if collapsed_type is not None:
            node["type"] = "number" if (openai_compatible and collapsed_type == "integer") else collapsed_type
            if openai_compatible and collapsed_type == "integer":
                node.setdefault("multipleOf", 1)
            node.pop(union_key, None)
            continue

        simplified = [_walk_schema(sub, openai_compatible=openai_compatible, depth=depth + 1) for sub in branches]
        if openai_compatible:
            try:
                canon = {json.dumps(sub, sort_keys=True) for sub in simplified}
            except TypeError:
                canon = set()
            if len(canon) == 1 and isinstance(simplified[0], dict):
                node.pop(union_key, None)
                for key, value in simplified[0].items():
                    node.setdefault(key, value)
                continue
        node[union_key] = simplified

    for container_key in ("properties", "patternProperties", "definitions", "$defs"):
        container = node.get(container_key)
        if isinstance(container, dict):
            for key, value in list(container.items()):
                container[key] = _walk_schema(value, openai_compatible=openai_compatible, depth=depth + 1)

    if "items" in node:
        node["items"] = _walk_schema(node["items"], openai_compatible=openai_compatible, depth=depth + 1)

    if isinstance(node.get("allOf"), list):
        node["allOf"] = [
            _walk_schema(item, openai_compatible=openai_compatible, depth=depth + 1)
            for item in node["allOf"]
        ]

    for cond_key in ("if", "then", "else"):
        if cond_key in node:
            node[cond_key] = _walk_schema(node[cond_key], openai_compatible=openai_compatible, depth=depth + 1)

    return node


def _lookup_ref(ref_path: str, root_schema: dict[str, Any]) -> dict[str, Any] | None:
    if ref_path.startswith("#/$defs/"):
        container = root_schema.get("$defs")
        name = ref_path[len("#/$defs/"):]
    elif ref_path.startswith("#/definitions/"):
        container = root_schema.get("definitions")
        name = ref_path[len("#/definitions/"):]
    elif ref_path.startswith("#/components/schemas/"):
        container = (root_schema.get("components") or {}).get("schemas")
        name = ref_path[len("#/components/schemas/"):]
    else:
        return None
    if isinstance(container, dict) and isinstance(container.get(name), dict):
        return container[name]
    return None


def resolve_schema_refs(
    node: Any,
    root_schema: dict[str, Any],
    *,
    depth: int = 0,
    seen_refs: frozenset[str] = frozenset(),
) -> Any:
    """Inline local JSON Schema ``$ref`` pointers with cycle and depth guards."""
    if depth > _MAX_SCHEMA_DEPTH:
        return node
    if isinstance(node, list):
        return [
            resolve_schema_refs(item, root_schema, depth=depth + 1, seen_refs=seen_refs)
            for item in node
        ]
    if not isinstance(node, dict):
        return node

    resolved = dict(node)
    ref_path = resolved.get("$ref")
    if isinstance(ref_path, str) and ref_path not in seen_refs:
        target = _lookup_ref(ref_path, root_schema)
        if target is not None:
            resolved.pop("$ref", None)
            merged = deepcopy(target)
            for key, value in resolved.items():
                merged.setdefault(key, value)
            return resolve_schema_refs(
                merged,
                root_schema,
                depth=depth + 1,
                seen_refs=seen_refs | {ref_path},
            )

    for key, value in list(resolved.items()):
        if key in ("$defs", "definitions"):
            continue
        if isinstance(value, (dict, list)):
            resolved[key] = resolve_schema_refs(
                value, root_schema, depth=depth + 1, seen_refs=seen_refs
            )
    return resolved


def _has_unresolved_refs(node: Any) -> bool:
    if isinstance(node, dict):
        if "$ref" in node:
            return True
        return any(_has_unresolved_refs(v) for k, v in node.items() if k not in ("$defs", "definitions"))
    if isinstance(node, list):
        return any(_has_unresolved_refs(item) for item in node)
    return False


def generate_example_from_schema(schema: dict[str, Any], *, depth: int = 0) -> Any:
    """Generate a compact example value from a JSON Schema for LLM tool guidance."""
    if depth > 6 or not isinstance(schema, dict):
        return None
    if "default" in schema:
        return schema["default"]
    enum_vals = schema.get("enum")
    if isinstance(enum_vals, list) and enum_vals:
        return enum_vals[0]

    schema_type = schema.get("type")
    if schema_type == "object" or ("properties" in schema and schema_type is None):
        props = schema.get("properties")
        if not isinstance(props, dict):
            return {}
        return {
            name: val
            for name, prop_schema in props.items()
            if isinstance(prop_schema, dict)
            and (val := generate_example_from_schema(prop_schema, depth=depth + 1)) is not None
        }
    if schema_type == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            item_val = generate_example_from_schema(items, depth=depth + 1)
            return [item_val] if item_val is not None else []
        return []
    if schema_type == "string":
        fmt = schema.get("format")
        if fmt == "date-time":
            return "2025-01-01T00:00:00Z"
        if fmt == "date":
            return "2025-01-01"
        if fmt == "email":
            return "analyst@example.com"
        if fmt == "uri":
            return "https://example.com"
        return schema.get("title", "string")
    if schema_type == "integer":
        return 1
    if schema_type == "number":
        return 1.0
    if schema_type == "boolean":
        return True
    return None


def sanitize_tool_schema(
    schema: dict[str, Any],
    *,
    openai_compatible: bool = False,
) -> dict[str, Any]:
    """Normalize a tool JSON Schema for strict and optional OpenAI-compatible clients."""
    copied = deepcopy(schema)
    inlined = resolve_schema_refs(copied, copied)
    if isinstance(inlined, dict) and not _has_unresolved_refs(inlined):
        inlined.pop("$defs", None)
        inlined.pop("definitions", None)
    normalized = _walk_schema(inlined, openai_compatible=openai_compatible, depth=0)
    if isinstance(normalized, dict) and "additionalProperties" not in normalized:
        normalized["additionalProperties"] = False
    return normalized


__all__ = [
    "generate_example_from_schema",
    "humanize_tool_name",
    "resolve_schema_refs",
    "sanitize_tool_schema",
]
