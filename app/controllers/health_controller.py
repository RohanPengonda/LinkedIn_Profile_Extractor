import time
from datetime import datetime, timezone
from fastapi import APIRouter
from app.config import has_linkedin_auth

router = APIRouter()
START_TIME = time.time()


@router.get("/health")
async def get_health() -> dict:
    """Public liveness check that passes even without LinkedIn credentials set."""
    return {
        "status": "ok",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "authConfigured": has_linkedin_auth(),
        "uptimeSeconds": round(time.time() - START_TIME, 2),
    }
