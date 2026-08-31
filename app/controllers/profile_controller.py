from typing import Annotated
from fastapi import APIRouter, Body, Query, Request, status, HTTPException
from pydantic import BaseModel, Field
from app.models.linkedin import ProfileRequest, LinkedInProfileData, ApiSuccessResponse
from app.services.linkedin.profile_resolver import ProfileResolver
from app.services.linkedin.linkedin_client import shared_client
from app.middleware.rate_limiter import limiter
from app.config import get_settings

router = APIRouter()
resolver = ProfileResolver(client=shared_client)
settings = get_settings()


class SetCookieRequest(BaseModel):
    li_at: str = Field(..., description="LinkedIn li_at session cookie.")
    jsessionid: str | None = Field(
        default=None, description="Optional LinkedIn JSESSIONID cookie (format: \"ajax:...\")."
    )


@router.post("/api/cookie", response_model=ApiSuccessResponse[dict])
async def set_cookie(payload: SetCookieRequest) -> ApiSuccessResponse[dict]:
    """Stores a user-provided li_at (and optional jsessionid) for the running process."""
    session = shared_client.set_explicit_session(payload.li_at, payload.jsessionid)
    return ApiSuccessResponse(
        success=True,
        data={
            "message": "LinkedIn cookie stored for the current session.",
            "liAtSet": bool(session.li_at),
            "jsessionidSet": bool(session.jsessionid),
        },
    )


@router.delete("/api/cookie", response_model=ApiSuccessResponse[dict])
async def clear_cookie() -> ApiSuccessResponse[dict]:
    """Clears any user-provided LinkedIn cookie (falls back to browser/.env)."""
    shared_client.clear_explicit_session()
    return ApiSuccessResponse(
        success=True,
        data={"message": "User-provided LinkedIn cookie cleared. Falling back to browser/.env."},
    )


@router.post(
    "/api/profile",
    response_model=ApiSuccessResponse[LinkedInProfileData],
    status_code=status.HTTP_200_OK,
)
@limiter.limit(f"{settings.rate_limit_max}/{settings.rate_limit_window_seconds} seconds")
async def post_profile(
    request: Request, payload: ProfileRequest
) -> ApiSuccessResponse[LinkedInProfileData]:
    """Resolves and returns structured LinkedIn profile data via POST body."""
    profile_data = await resolver.resolve_profile(payload.url)
    return ApiSuccessResponse(success=True, data=profile_data)


@router.get(
    "/api/profile",
    response_model=ApiSuccessResponse[LinkedInProfileData],
    status_code=status.HTTP_200_OK,
)
@limiter.limit(f"{settings.rate_limit_max}/{settings.rate_limit_window_seconds} seconds")
async def get_profile_by_query(
    request: Request,
    url: Annotated[str | None, Query(description="LinkedIn profile URL")] = None,
) -> ApiSuccessResponse[LinkedInProfileData]:
    """Resolves and returns structured LinkedIn profile data via GET query string."""
    if not url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "code": "MISSING_URL_PARAMETER",
                "message": 'Missing required query parameter "url". Example: GET /api/profile?url=https://www.linkedin.com/in/username/',
            },
        )

    profile_data = await resolver.resolve_profile(url)
    return ApiSuccessResponse(success=True, data=profile_data)
