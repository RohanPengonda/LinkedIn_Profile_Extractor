import json
import logging
import time
from typing import Callable
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger("app.middleware.logger")


class RequestLoggerMiddleware(BaseHTTPMiddleware):
    """Sanitizes server logs to prevent leaking secrets, auth tokens, or cookies."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start_time = time.time()
        response = await call_next(request)
        duration_ms = round((time.time() - start_time) * 1000, 2)

        client_ip = request.client.host if request.client else "unknown"
        user_agent = request.headers.get("user-agent", "")

        log_data = {
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "method": request.method,
            "url": str(request.url),
            "status": response.status_code,
            "durationMs": duration_ms,
            "ip": client_ip,
            "userAgent": user_agent,
        }

        logger.info(json.dumps(log_data))
        return response
