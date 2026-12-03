import asyncio

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import TextContent, Tool
from pydantic import ValidationError

from diagnostics.contracts import EVENTS, Health, MAX_EVENTS, RecentEvents, TOOL
from diagnostics.transport import InvalidResponse, LimitedTransport
from .observations import ProbeResult


def matches_contract(tool: Tool) -> bool:
    """Ignore display titles. Accept only the reviewed name and argument schema."""
    schema = dict(tool.inputSchema)
    schema.pop("title", None)
    props = schema.pop("properties", {})
    expected = {"service_id": {"type": "string"}}
    if tool.name == EVENTS:
        expected["limit"] = {"type": "integer", "minimum": 1, "maximum": MAX_EVENTS}
    if not isinstance(props, dict) or not all(isinstance(v, dict) for v in props.values()):
        return False
    normalized = {name: {k: v for k, v in spec.items() if k != "title"} for name, spec in props.items()}
    return (
        tool.name in (TOOL, EVENTS) and tool.outputSchema is None and normalized == expected
        and schema == {"type": "object", "required": list(expected)}
    )


def valid_arguments(name: str, arguments: dict, service_id: str) -> bool:
    if arguments.get("service_id") != service_id or service_id != "order-service":
        return False
    if name == TOOL:
        return set(arguments) == {"service_id"}
    limit = arguments.get("limit")
    return (name == EVENTS and set(arguments) == {"service_id", "limit"}
            and type(limit) is int and 1 <= limit <= MAX_EVENTS)


class DiagnosticClient:
    """One initialize/list/call exchange against the local Compose gateway."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, deadline: float = 5.0) -> None:
        self.transport = transport
        self.deadline = deadline

    async def observe(self, service_id: str) -> ProbeResult:
        if service_id != "order-service":
            return ProbeResult(outcome="unknown_service")
        return await self.invoke(TOOL, {"service_id": service_id})

    async def invoke(self, name: str, arguments: dict) -> ProbeResult:
        if not valid_arguments(name, arguments, "order-service"):
            return ProbeResult(outcome="invalid_request")
        transport = LimitedTransport(self.transport or httpx.AsyncHTTPTransport(), 16_384)
        # SDK task groups can wrap a transport exception during session teardown.
        try:
            async with asyncio.timeout(self.deadline), httpx.AsyncClient(
                transport=transport, timeout=self.deadline, trust_env=False, headers={"Accept-Encoding": "identity"},
            ) as client:
                async with streamable_http_client("http://127.0.0.1:8001/mcp", http_client=client) as (rx, tx, _):
                    async with ClientSession(rx, tx) as session:
                        await session.initialize()
                        catalog = await session.list_tools()
                        if (catalog.nextCursor or len(catalog.tools) != 2
                                or {t.name for t in catalog.tools} != {TOOL, EVENTS}
                                or not all(matches_contract(t) for t in catalog.tools)):
                            return ProbeResult(outcome="invalid_response")
                        result = await session.call_tool(name, arguments)
                        if result.isError:
                            code = result.content[0].text if len(result.content) == 1 and isinstance(
                                result.content[0], TextContent
                            ) else None
                            if code in ("timeout", "invalid_response", "unknown_service"):
                                return ProbeResult(outcome=code)
                            return ProbeResult(outcome="tool_failure")
                        if result.content:
                            return ProbeResult(outcome="invalid_response")
                        if name == EVENTS:
                            batch = RecentEvents.model_validate(result.structuredContent)
                            if len(batch.events) > arguments["limit"]:
                                return ProbeResult(outcome="invalid_response")
                            return ProbeResult(outcome="observed", events=batch)
                        return ProbeResult(outcome="observed", health=Health.model_validate(result.structuredContent))
        except* (TimeoutError, httpx.TimeoutException):
            outcome = "timeout"
        except* (httpx.HTTPError, McpError):
            outcome = "mcp_unavailable"
        except* (InvalidResponse, ValidationError):
            outcome = "invalid_response"
        return ProbeResult(outcome=outcome)
