import logging
from fastapi import Request, status
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError, HTTPException
from slowapi.errors import RateLimitExceeded

logger = logging.getLogger(__name__)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Handles FastAPI HTTPExceptions and returns standardized JSON response."""
    status_code = exc.status_code
    detail = exc.detail

    if isinstance(detail, dict) and "code" in detail and "message" in detail:
        code = detail["code"]
        message = detail["message"]
        details = detail.get("details")
    else:
        code = "HTTP_ERROR" if status_code != 500 else "INTERNAL_SERVER_ERROR"
        message = str(detail) if detail else "An unexpected error occurred."
        details = None

    error_payload = {
        "success": False,
        "error": {
            "code": code,
            "message": message,
        },
    }
    if details:
        error_payload["error"]["details"] = details

    return JSONResponse(status_code=status_code, content=error_payload)


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Handles input validation errors (e.g., malformed body/query)."""
    error_payload = {
        "success": False,
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "Invalid request payload or parameters.",
            "details": exc.errors(),
        },
    }
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content=error_payload)


async def rate_limit_exception_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """Handles Slowapi rate limit exceeded exceptions."""
    error_payload = {
        "success": False,
        "error": {
            "code": "TOO_MANY_REQUESTS",
            "message": f"Rate limit exceeded. {exc.detail}",
        },
    }
    return JSONResponse(status_code=status.HTTP_429_TOO_MANY_REQUESTS, content=error_payload)


async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Handles uncaught server exceptions."""
    logger.exception("Uncaught server exception:", exc_info=exc)
    error_payload = {
        "success": False,
        "error": {
            "code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected internal server error occurred.",
        },
    }
    return JSONResponse(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, content=error_payload)
