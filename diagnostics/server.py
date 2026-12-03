import asyncio

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from pydantic import ValidationError
from starlette.applications import Starlette

from .contracts import Health
from .transport import InvalidResponse, LimitedTransport


def failure(code: str) -> CallToolResult:
    return CallToolResult(isError=True, content=[TextContent(type="text", text=code)])


def create_server(transport: httpx.AsyncBaseTransport | None = None) -> FastMCP:
    """Only order-service's internal health endpoint can be addressed."""
    server = FastMCP(
        "order-diagnostics", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=["127.0.0.1:8001"]),
    )

    @server.tool()
    async def get_service_health(service_id: str) -> CallToolResult:
        """Read the configured synthetic service's health once."""
        if service_id != "order-service":
            return failure("unknown_service")
        try:
            async with asyncio.timeout(2), httpx.AsyncClient(
                transport=LimitedTransport(transport or httpx.AsyncHTTPTransport(), 1024),
                headers={"Accept-Encoding": "identity"}, trust_env=False, timeout=2,
            ) as client:
                response = await client.get("http://order-service:8000/health")
                response.raise_for_status()
                health = Health.model_validate_json(response.content)
        except (TimeoutError, httpx.TimeoutException):
            return failure("timeout")
        except (InvalidResponse, ValidationError):
            return failure("invalid_response")
        except httpx.HTTPError:
            return failure("tool_failure")
        return CallToolResult(content=[], structuredContent=health.model_dump(mode="json"))

    return server


def app() -> Starlette:
    """Uvicorn factory for the SDK's Streamable HTTP ASGI application."""
    return create_server().streamable_http_app()
