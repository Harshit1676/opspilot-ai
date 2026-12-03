import asyncio
import re
from typing import Annotated

import httpx
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from pydantic import Field, ValidationError
from starlette.applications import Starlette

from .contracts import (
    CHALLENGE_META,
    MAX_EVENTS,
    UUID4_PATTERN,
    Health,
    RecentEvents,
    VerificationHealth,
)
from .transport import InvalidResponse, LimitedTransport


def failure(code: str) -> CallToolResult:
    return CallToolResult(isError=True, content=[TextContent(type="text", text=code)])


def create_server(transport: httpx.AsyncBaseTransport | None = None) -> FastMCP:
    """Expose only the synthetic order service's health and recent event reads."""
    server = FastMCP(
        "order-diagnostics",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=["127.0.0.1:8001"]),
    )

    async def fetch(
        service_id: str,
        path: str,
        model: type[Health] | type[RecentEvents],
        limit: int | None = None,
        challenge: str | None = None,
    ) -> CallToolResult:
        if service_id != "order-service":
            return failure("unknown_service")
        try:
            async with (
                asyncio.timeout(2),
                httpx.AsyncClient(
                    transport=LimitedTransport(
                        transport or httpx.AsyncHTTPTransport(), 1024 if limit is None else 4096
                    ),
                    headers={"Accept-Encoding": "identity"},
                    trust_env=False,
                    timeout=2,
                ) as client,
            ):
                params = {"limit": limit} if limit else {}
                if challenge is not None:
                    params = {"challenge": challenge}
                response = await client.get("http://order-service:8000" + path, params=params)
                response.raise_for_status()
                data = model.model_validate_json(response.content)
                if isinstance(data, RecentEvents) and len(data.events) > limit:
                    return failure("invalid_response")
        except (TimeoutError, httpx.TimeoutException):
            return failure("timeout")
        except (InvalidResponse, ValidationError):
            return failure("invalid_response")
        except httpx.HTTPError:
            return failure("tool_failure")
        if isinstance(data, VerificationHealth):
            if data.challenge != challenge:
                return failure("invalid_response")
            return CallToolResult(
                content=[],
                structuredContent=data.model_dump(mode="json", exclude={"challenge"}),
                _meta={CHALLENGE_META: data.challenge},
            )
        return CallToolResult(content=[], structuredContent=data.model_dump(mode="json"))

    @server.tool()
    async def get_service_health(service_id: str, ctx: Context) -> CallToolResult:
        """Read the synthetic service's health."""
        meta = ctx.request_context.meta
        extra = (meta.model_extra or {}) if meta is not None else {}
        if CHALLENGE_META in extra:
            challenge = extra[CHALLENGE_META]
            if not isinstance(challenge, str) or not re.fullmatch(UUID4_PATTERN, challenge):
                return failure("invalid_response")
            return await fetch(service_id, "/verification/health", VerificationHealth, challenge=challenge)
        return await fetch(service_id, "/health", Health)

    @server.tool()
    async def get_recent_events(
        service_id: str, limit: Annotated[int, Field(strict=True, ge=1, le=MAX_EVENTS)]
    ) -> CallToolResult:
        """Read a bounded sample of synthetic events."""
        return await fetch(service_id, "/events", RecentEvents, limit)

    return server


def app() -> Starlette:
    """Uvicorn factory for the SDK's Streamable HTTP ASGI application."""
    return create_server().streamable_http_app()
