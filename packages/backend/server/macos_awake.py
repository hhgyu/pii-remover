"""ASGI wrapper that keeps macOS awake on AC during real requests, not health checks."""

from contextlib import suppress
from os import getpid
from subprocess import DEVNULL, Popen

from starlette.types import ASGIApp, Receive, Scope, Send



class AwakeOnAC:
    def __init__(self, app: ASGIApp) -> None:
        self.inner = app
        self.active = 0
        self.assertion: Popen[bytes] | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(
            ("/redact", "/warmup", "/openai", "/anthropic", "/codex")
        ):
            await self.inner(scope, receive, send)
            return
        self.active += 1
        if self.assertion is None:
            with suppress(OSError):
                self.assertion = Popen(
                    ["/usr/bin/caffeinate", "-s", "-w", str(getpid())],
                    stdout=DEVNULL, stderr=DEVNULL,
                )
        try:
            await self.inner(scope, receive, send)
        finally:
            self.active -= 1
            if self.active == 0 and self.assertion is not None:
                with suppress(ProcessLookupError):
                    self.assertion.terminate()
                self.assertion.wait()
                self.assertion = None
