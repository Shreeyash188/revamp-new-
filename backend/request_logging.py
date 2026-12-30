"""Record backend activity without request data, path parameters or query strings."""
import logging
from time import monotonic


logger = logging.getLogger("backend.requests")


class RequestLogMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        started = monotonic()
        status = 500

        async def forward(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, forward)
        finally:
            route = getattr(scope.get("route"), "path", "<unmatched>")
            logger.info("%s %s status=%d duration_ms=%.1f", scope["method"], route,
                        status, (monotonic() - started) * 1000)
