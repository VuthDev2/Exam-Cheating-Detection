"""Small in-process ASGI test client using only the standard library.

This avoids adding an HTTP client dependency. Tests drive the ASGI
application directly with deterministic request/response messages.
"""

import asyncio
import json
from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class APIResponse:
    status_code: int
    headers: dict
    body: bytes
    server_exception: Exception | None = None

    def json(self):
        return json.loads(self.body.decode("utf-8"))


def asgi_request(app, method, path, *, headers=None, json_body=None):
    """Send one HTTP request to an ASGI app and return the response.

    The application runs in a fresh event loop. If the app re-raises
    after sending an error response (Starlette does this for the
    generic exception handler), the response is still returned and
    the exception is kept on ``server_exception``.
    """
    parsed = urlsplit(path)
    body = b""
    request_headers = {"host": "testserver"}
    if json_body is not None:
        body = json.dumps(json_body).encode("utf-8")
        request_headers["content-type"] = "application/json"
        request_headers["content-length"] = str(len(body))
    if headers:
        for name, value in headers.items():
            request_headers[name.lower()] = str(value)
    header_items = [
        (name.encode("latin-1"), value.encode("latin-1"))
        for name, value in request_headers.items()
    ]

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": parsed.path,
        "raw_path": parsed.path.encode("utf-8"),
        "query_string": parsed.query.encode("utf-8"),
        "root_path": "",
        "headers": header_items,
        "client": ("testclient", 12345),
        "server": ("testserver", 80),
    }

    async def _run():
        messages = []
        delivered = False
        caught = None

        async def receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {
                    "type": "http.request",
                    "body": body,
                    "more_body": False,
                }
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)

        try:
            await app(scope, receive, send)
        except Exception as error:  # ServerErrorMiddleware re-raises
            started = any(
                message["type"] == "http.response.start"
                for message in messages
            )
            if not started:
                raise
            caught = error
        return messages, caught

    messages, caught = asyncio.run(_run())
    start = next(
        message for message in messages
        if message["type"] == "http.response.start"
    )
    response_headers = {}
    for name, value in start.get("headers", []):
        response_headers[name.decode("latin-1").lower()] = (
            value.decode("latin-1")
        )
    response_body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    return APIResponse(
        status_code=start["status"],
        headers=response_headers,
        body=response_body,
        server_exception=caught,
    )


def asgi_lifespan(app, during=None):
    """Run one app lifespan startup and shutdown cycle."""
    async def _run():
        async with app.router.lifespan_context(app):
            if during is not None:
                during()

    asyncio.run(_run())
