"""Small synchronous wrapper around HTTPX's asynchronous ASGI transport."""

import asyncio
from typing import Any

import httpx
from fastapi import FastAPI


class ASGITestClient:
    """Issue in-process HTTP requests without starting a server."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app

    def get(self, path: str, **kwargs: Any) -> httpx.Response:
        """Send a GET request to the ASGI application."""
        return asyncio.run(self._request("GET", path, **kwargs))

    def post(self, path: str, **kwargs: Any) -> httpx.Response:
        """Send a POST request to the ASGI application."""
        return asyncio.run(self._request("POST", path, **kwargs))

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        transport = httpx.ASGITransport(
            app=self.app,
            raise_app_exceptions=False,
        )
        async with httpx.AsyncClient(
            transport=transport,
            base_url="http://testserver",
        ) as client:
            return await client.request(method, path, **kwargs)
