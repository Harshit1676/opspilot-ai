"""Recovery-only MCP gateway. The diagnostic catalog and clients remain independent."""

import os
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, ContentBlock
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from .recovery_contract import (
    APPLY,
    LOOKUP,
    PATH,
    Clock,
    Receipt,
    authenticated,
    key_bytes,
    verify_grant,
)
from .server import failure
from .transport import LimitedTransport


class RecoveryMCP(FastMCP):
    """Reject unreviewed wire arguments before FastMCP's argument coercion."""

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> Sequence[ContentBlock] | dict | CallToolResult:
        if (
            name not in (APPLY, LOOKUP)
            or not isinstance(arguments, dict)
            or set(arguments) != {"execution_id"}
            or not isinstance(arguments["execution_id"], str)
        ):
            return failure("invalid_request")
        raw_id = arguments["execution_id"]
        try:
            if str(UUID(raw_id)) != raw_id:
                return failure("invalid_request")
        except ValueError:
            return failure("invalid_request")
        return await super().call_tool(name, arguments)


def create_gateway(
    executor_token: str,
    target_token: str,
    public_key: Ed25519PublicKey,
    clock: Clock = time.time,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Starlette:
    if not executor_token or not target_token or executor_token == target_token:
        raise ValueError("Distinct hop credentials required")
    server = RecoveryMCP(
        "order-recovery",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=["127.0.0.1:8002"]),
    )

    @asynccontextmanager
    async def target_client() -> AsyncIterator[httpx.AsyncClient]:
        async with httpx.AsyncClient(
            transport=LimitedTransport(transport or httpx.AsyncHTTPTransport(), 8192),
            timeout=2,
            base_url="http://order-service:8000",
            trust_env=False,
            follow_redirects=False,
            headers={"Authorization": "Bearer " + target_token, "Accept-Encoding": "identity"},
        ) as client:
            yield client

    @server.tool()
    async def apply_approved_recovery(execution_id: str, ctx: Context) -> CallToolResult:
        try:
            grant = ctx.request_context.request.headers.get("x-opspilot-grant", "")
            ident = UUID(execution_id)
            binding = verify_grant(grant, ident, public_key, clock())
            async with target_client() as client:
                response = await client.post(
                    PATH + "/clear-seeded-database-fault",
                    json={"execution_id": execution_id},
                    headers={"X-OpsPilot-Grant": grant},
                )
                response.raise_for_status()
                receipt = Receipt.model_validate_json(response.content)
                if receipt.binding != binding:
                    return failure("invalid_receipt")
        except (ValueError, httpx.HTTPError, jwt.PyJWTError):
            return failure("recovery_unconfirmed")
        return CallToolResult(content=[], structuredContent=receipt.model_dump(mode="json"))

    @server.tool()
    async def get_recovery_receipt(execution_id: str) -> CallToolResult:
        try:
            ident = UUID(execution_id)
            async with target_client() as client:
                response = await client.get(f"{PATH}/receipts/{ident}")
                response.raise_for_status()
                receipt = Receipt.model_validate_json(response.content)
                if receipt.binding.execution_id != ident:
                    return failure("invalid_receipt")
        except (ValueError, httpx.HTTPError):
            return failure("receipt_unavailable")
        return CallToolResult(content=[], structuredContent=receipt.model_dump(mode="json"))

    application = server.streamable_http_app()

    async def authorize(request: Request, call_next: RequestResponseEndpoint) -> Response:
        if not authenticated(request, executor_token):
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)

    application.add_middleware(BaseHTTPMiddleware, dispatch=authorize)
    return application


def app() -> Starlette:
    return create_gateway(
        os.environ["OPSPILOT_EXECUTOR_TOKEN"],
        os.environ["OPSPILOT_TARGET_TOKEN"],
        Ed25519PublicKey.from_public_bytes(key_bytes("OPSPILOT_APPROVAL_PUBLIC_KEY")),
    )
