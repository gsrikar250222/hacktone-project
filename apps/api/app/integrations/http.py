"""Shared httpx helper: use an injected client (tests: httpx.MockTransport) or open a short-lived one."""
from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx


@asynccontextmanager
async def http(client: httpx.AsyncClient | None = None, timeout: float | httpx.Timeout = 10) -> AsyncIterator[httpx.AsyncClient]:  # noqa: ASYNC109
    if client is not None:
        yield client
    else:
        async with httpx.AsyncClient(timeout=timeout) as c:
            yield c
