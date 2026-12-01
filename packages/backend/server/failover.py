"""Optional remote-first routing with local fallback before request dispatch."""

from collections.abc import AsyncIterator

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.responses import Response

HOP_HEADERS = {
    b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
    b"te", b"trailer", b"transfer-encoding", b"upgrade", b"host",
}


def end_to_end(headers: httpx.Headers) -> list[tuple[bytes, bytes]]:
    excluded = HOP_HEADERS | {
        name.strip().lower() for name in headers.get("connection", "").encode().split(b",")
    }
    return [(name.lower(), value) for name, value in headers.raw if name.lower() not in excluded]


async def try_remote(
    request: Request, client: httpx.AsyncClient, primary: str
) -> Response | None:
    """Return None only if the remote was unavailable before sending any payload."""
    try:
        health = await client.get(primary + "/health", timeout=0.7)
        state = health.json()
        if not health.is_success or state.get("ok") is not True:
            return None
        if state.get("model_loaded") is not True and state.get("idle_unloaded") is not True:
            return None
    except (httpx.RequestError, ValueError, AttributeError):
        return None

    scope = request.scope
    raw_path = scope["raw_path"]
    if scope["query_string"]:
        raw_path += b"?" + scope["query_string"]
    url = httpx.URL(primary).copy_with(raw_path=raw_path)
    outgoing = httpx.Request(
        request.method, url, headers=end_to_end(httpx.Headers(request.headers.raw)),
        content=await request.body(),
    )
    try:
        upstream = await client.send(outgoing, stream=True)
    except httpx.RequestError:
        return JSONResponse(
            {"detail": "Selected redaction backend failed; request was not retried"},
            status_code=502,
        )

    async def body() -> AsyncIterator[bytes]:
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()

    response = StreamingResponse(body(), status_code=upstream.status_code)
    response.raw_headers = end_to_end(upstream.headers)
    return response
