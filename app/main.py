import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.config import get_settings, has_linkedin_auth
from app.routes.api import api_router
from app.middleware.logger import RequestLoggerMiddleware
from app.middleware.rate_limiter import limiter
from app.middleware.error_handler import (
    http_exception_handler,
    validation_exception_handler,
    rate_limit_exception_handler,
    generic_exception_handler,
)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("=======================================================")
    logger.info("🚀 LinkedIn Voyager API Service (Python FastAPI) is active")
    logger.info(f"📡 Environment: {settings.environment}")
    logger.info(
        f"🔑 Auth Status: {'CONFIGURED' if has_linkedin_auth() else 'UNCONFIGURED (Booted for health check)'}"
    )
    logger.info("=======================================================")
    yield
    logger.info("[Server] Shutting down application gracefully...")


app = FastAPI(
    title="LinkedIn Voyager API Service",
    description="Hosted reverse-engineered HTTPS API for structured LinkedIn profile data resolution.",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# Attach Slowapi Rate Limiter state
app.state.limiter = limiter

# Middleware Assembly
app.add_middleware(RequestLoggerMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Custom Standardized Exception Handlers
app.add_exception_handler(HTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)
app.add_exception_handler(RateLimitExceeded, rate_limit_exception_handler)
app.add_exception_handler(Exception, generic_exception_handler)

# Mount Routes
app.include_router(api_router)
