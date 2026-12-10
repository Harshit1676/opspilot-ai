"""Single-worker admission and drain for the classroom launcher."""

import asyncio
from collections.abc import AsyncIterator

from fastapi import Request

from .errors import ApiError


class Shutdown:
    def __init__(self) -> None:
        self.stopping = asyncio.Event()
        self.idle = asyncio.Event()
        self.idle.set()
        self.active = 0

    async def drain(self) -> None:
        self.stopping.set()
        await self.idle.wait()


async def admit(request: Request) -> AsyncIterator[None]:
    """Request scope includes response background work, including Recovery.drive."""
    state: Shutdown = request.app.state.shutdown
    write = request.method not in {"GET", "HEAD", "OPTIONS"}
    if state.stopping.is_set() and (write or request.url.path.endswith("/events")):
        raise ApiError(503, "shutting_down", "The operator service is shutting down.")
    if not write:
        yield
        return
    # Admission and the drain transition share one event loop, with no intervening await.
    state.active += 1
    state.idle.clear()
    try:
        yield
    finally:
        state.active -= 1
        if state.active == 0:
            state.idle.set()
