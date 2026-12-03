import httpx


class InvalidResponse(ValueError):
    """The peer returned content outside the bounded JSON contract."""


class LimitedTransport(httpx.AsyncBaseTransport):
    """Read identity-encoded HTTP bodies up to the byte budget before SDK parsing."""

    def __init__(self, inner: httpx.AsyncBaseTransport, limit: int) -> None:
        self.inner = inner
        self.limit = limit

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await self.inner.handle_async_request(request)
        try:
            if response.headers.get("content-encoding", "identity") != "identity":
                raise InvalidResponse("Unexpected encoding")
            body = bytearray()
            async for chunk in response.aiter_raw():
                if len(body) + len(chunk) > self.limit:
                    raise InvalidResponse("Response too large")
                body.extend(chunk)
            return httpx.Response(response.status_code, headers=response.headers, content=bytes(body))
        finally:
            await response.aclose()

    async def aclose(self) -> None:
        await self.inner.aclose()
