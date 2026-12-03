"""Fixed MCP peer, two known tools and a bounded reply. Never retry a mutation."""

import json
from uuid import UUID

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from diagnostics.recovery_contract import APPLY, LOOKUP, Receipt
from diagnostics.transport import LimitedTransport


class BeforeDispatch(Exception):
    """No mutation request carrying the grant left this client."""


class RecoveryTransport(LimitedTransport):
    """Attach the grant only to its single approved tools/call HTTP request."""

    def __init__(self, inner: httpx.AsyncBaseTransport, execution_id: UUID, grant: str | None) -> None:
        super().__init__(inner, 16384)
        self.execution_id = str(execution_id)
        self.grant = grant
        self.dispatched = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url != httpx.URL("http://127.0.0.1:8002/mcp"):
            raise ValueError("Unexpected recovery peer")
        if self.grant is not None and request.method == "POST":
            message = json.loads(await request.aread())
            if message.get("method") == "tools/call":
                params = message["params"]
                if (
                    self.dispatched
                    or params["name"] != APPLY
                    or params["arguments"] != {"execution_id": self.execution_id}
                ):
                    raise ValueError("Unapproved mutation attempt")
                self.dispatched = True
                request.headers["X-OpsPilot-Grant"] = self.grant
        return await super().handle_async_request(request)


class RecoveryClient:
    def __init__(self, token: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.token = token
        self.transport = transport

    async def call(self, execution_id: UUID, grant: str | None = None) -> Receipt | None:
        wire = RecoveryTransport(self.transport or httpx.AsyncHTTPTransport(), execution_id, grant)
        try:
            receipt = await self._exchange(wire, execution_id, grant is not None)
        except Exception:
            if grant is not None and not wire.dispatched:
                raise BeforeDispatch() from None
            raise
        if grant is not None and not wire.dispatched:
            raise BeforeDispatch()
        return receipt

    async def _exchange(self, wire: RecoveryTransport, execution_id: UUID, mutate: bool) -> Receipt | None:
        headers = {"Authorization": "Bearer " + self.token, "Accept-Encoding": "identity"}
        async with (
            httpx.AsyncClient(transport=wire, headers=headers, timeout=5, trust_env=False) as client,
            streamable_http_client("http://127.0.0.1:8002/mcp", http_client=client) as (rx, tx, _),
            ClientSession(rx, tx) as session,
        ):
            await session.initialize()
            catalog = await session.list_tools()
            expected = {APPLY: {"execution_id"}, LOOKUP: {"execution_id"}}
            if (
                catalog.nextCursor
                or len(catalog.tools) != 2
                or {t.name for t in catalog.tools} != set(expected)
            ):
                return None
            for tool in catalog.tools:
                schema = tool.inputSchema
                fields = schema.get("properties", {})
                if (
                    schema.get("type") != "object"
                    or set(fields) != expected[tool.name]
                    or set(schema.get("required", [])) != set(fields)
                    or any(v.get("type") != "string" for v in fields.values())
                ):
                    return None
            args = {"execution_id": str(execution_id)}

            result = await session.call_tool(APPLY if mutate else LOOKUP, args)
            if result.isError or result.content:
                return None
            return Receipt.model_validate(result.structuredContent)
