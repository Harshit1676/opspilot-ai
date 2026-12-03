import asyncio

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import TextContent, Tool
from pydantic import ValidationError

from diagnostics.contracts import Health, TOOL
from diagnostics.transport import InvalidResponse, LimitedTransport
from .observations import ProbeResult


def matches_contract(tool: Tool) -> bool:
    """Ignore display titles. Accept only the reviewed name and argument schema."""
    schema = dict(tool.inputSchema)
    schema.pop("title", None)
    props = schema.pop("properties", {})
    if not isinstance(props, dict) or set(props) != {"service_id"}:
        return False
    param = props["service_id"]
    return (
        tool.name == TOOL and tool.outputSchema is None
        and schema == {"type": "object", "required": ["service_id"]}
        and isinstance(param, dict) and {k: v for k, v in param.items() if k != "title"} == {"type": "string"}
    )


class DiagnosticClient:
    """One initialize/list/call exchange against the local Compose gateway."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None, deadline: float = 5.0) -> None:
        self.transport = transport
        self.deadline = deadline

    async def observe(self, service_id: str) -> ProbeResult:
        if service_id != "order-service":
            return ProbeResult(outcome="unknown_service")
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
                        if catalog.nextCursor or len(catalog.tools) != 1 or not matches_contract(catalog.tools[0]):
                            return ProbeResult(outcome="invalid_response")
                        result = await session.call_tool(TOOL, {"service_id": service_id})
                        if result.isError:
                            code = result.content[0].text if len(result.content) == 1 and isinstance(
                                result.content[0], TextContent
                            ) else None
                            if code in ("timeout", "invalid_response", "unknown_service"):
                                return ProbeResult(outcome=code)
                            return ProbeResult(outcome="tool_failure")
                        return ProbeResult(outcome="observed", health=Health.model_validate(result.structuredContent))
        except* (TimeoutError, httpx.TimeoutException):
            outcome = "timeout"
        except* (httpx.HTTPError, McpError):
            outcome = "mcp_unavailable"
        except* (InvalidResponse, ValidationError):
            outcome = "invalid_response"
        return ProbeResult(outcome=outcome)
