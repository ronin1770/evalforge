"""Small ASGI middleware used by the HTTP API."""

from __future__ import annotations

import re

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import APIContractError


class RequestBodyLimitMiddleware:
    """Reject declared or streamed request bodies that exceed a byte limit."""

    def __init__(
        self, app: ASGIApp, max_bytes: int, import_bytes: int, api_prefix: str
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.import_bytes = import_bytes
        self.import_path = re.compile(
            r"^"
            + re.escape(api_prefix)
            + r"/tenants/[0-9a-fA-F-]+/datasets/[0-9a-fA-F-]+/import$"
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        max_bytes = (
            self.import_bytes
            if scope.get("method") == "POST"
            and self.import_path.fullmatch(scope.get("path", ""))
            else self.max_bytes
        )
        headers = dict(scope.get("headers", []))
        try:
            if int(headers.get(b"content-length", b"0")) > max_bytes:
                await self._reject(scope, receive, send)
                return
        except ValueError:
            pass

        consumed = 0

        async def limited_receive() -> Message:
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > max_bytes:
                    raise APIContractError("Request too large", status_code=413)
            return message

        try:
            await self.app(scope, limited_receive, send)
        except APIContractError as exc:
            if exc.status_code != 413:
                raise
            await self._reject(scope, receive, send)

    @staticmethod
    async def _reject(scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=413,
            content={"detail": "Request too large"},
        )
        await response(scope, receive, send)
