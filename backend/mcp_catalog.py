from typing import Any

from mcp.types import Tool


def matches_arguments(tool: Tool, expected: dict[str, dict[str, Any]]) -> bool:
    """Compare the complete reviewed schema, ignoring optional display titles."""
    schema = dict(tool.inputSchema)
    if not isinstance(schema.pop("title", ""), str):
        return False
    props = schema.pop("properties", None)
    if not isinstance(props, dict) or props.keys() != expected.keys():
        return False
    for name, spec in props.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("title", ""), str):
            return False
        if {k: v for k, v in spec.items() if k != "title"} != expected[name]:
            return False
    return tool.outputSchema is None and schema == {"type": "object", "required": list(expected)}
