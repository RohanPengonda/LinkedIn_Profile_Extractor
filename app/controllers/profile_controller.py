from typing import Annotated
from fastapi import APIRouter, Body, Query, Request, status, HTTPException
from app.models.linkedin import ProfileRequest, LinkedInProfileData, ApiSuccessResponse
from app.services.linkedin.profile_resolver import ProfileResolver

router = APIRouter()
resolver = ProfileResolver()


@router.post(
    "/api/profile",
    response_model=ApiSuccessResponse[LinkedInProfileData],
    status_code=status.HTTP_200_OK,
)
async def post_profile(payload: ProfileRequest) -> ApiSuccessResponse[LinkedInProfileData]:
    """Resolves and returns structured LinkedIn profile data via POST body."""
    profile_data = await resolver.resolve_profile(payload.url)
    return ApiSuccessResponse(success=True, data=profile_data)


@router.get(
    "/api/profile",
    response_model=ApiSuccessResponse[LinkedInProfileData],
    status_code=status.HTTP_200_OK,
)
async def get_profile_by_query(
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
