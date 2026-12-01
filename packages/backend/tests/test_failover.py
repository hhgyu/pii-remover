"""Remote routing tests without model downloads or a network listener."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.testclient import TestClient

from server.failover import try_remote


@pytest.mark.parametrize(
    ("health_status", "remote_status", "expected"),
    [(200, 201, 201), (503, 201, 202), (200, None, 502)],
)
def test_forward_only_after_health_check(
    health_status: int, remote_status: int | None, expected: int
) -> None:
    dispatched: list[bytes] = []

    class Body(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b"remote"

    def transport(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(health_status, json={"ok": True, "model_loaded": True})
        dispatched.append(request.content)
        assert request.url.query == b"x=1"
        if remote_status is None:
            raise httpx.ReadError("connection closed after dispatch", request=request)

        return httpx.Response(remote_status, stream=Body())

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            app.state.test_client = client
            yield

    app = FastAPI(lifespan=lifespan)

    @app.post("/redact")
    async def redact(request: Request) -> Response:
        response = await try_remote(request, request.app.state.test_client, "http://primary")
        if response is not None:
            return response
        return Response(await request.body(), status_code=202)

    with TestClient(app) as http:
        response = http.post("/redact?x=1", content=b"sample")
    assert response.status_code == expected
    if expected in (201, 202):
        assert response.content == (b"remote" if expected == 201 else b"sample")
    assert dispatched == ([] if health_status != 200 else [b"sample"])
