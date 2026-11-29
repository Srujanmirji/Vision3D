from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .schemas import Error, ErrorResponse


class UploadBodyLimit:
    """Bound the multipart envelope before the parser can spool oversized uploads."""

    def __init__(self, app: ASGIApp, limit: int, path_limits: dict[str, int] | None = None) -> None:
        self.app = app
        self.limit = limit
        self.path_limits = path_limits or {}

    def limit_for(self, path: str) -> int:
        """Exact paths first; keys starting with "*" match any path ending with the rest (for token paths)."""
        if path in self.path_limits:
            return self.path_limits[path]
        for key, limit in self.path_limits.items():
            if key.startswith("*") and path.endswith(key[1:]):
                return limit
        return self.limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        limit = self.limit_for(scope["path"])
        length = Headers(scope=scope).get("content-length", "")
        if length.isascii() and length.isdecimal() and (len(length) > 20 or int(length) > limit):
            error = Error(code="INVALID_IMAGE", message="The upload exceeds the size limit.")
            response = JSONResponse(
                ErrorResponse(error=error).model_dump(),
                status_code=413,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)
            return
        received = 0

        async def bounded_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise HTTPException(status_code=413)
            return message

        await self.app(scope, bounded_receive, send)
