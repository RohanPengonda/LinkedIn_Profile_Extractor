import re
import logging
from fastapi import HTTPException, status
from app.models.linkedin import LinkedInProfileData
from app.services.linkedin.linkedin_client import LinkedInClient
from app.services.linkedin.transformer import transform_linkedin_profile

logger = logging.getLogger(__name__)

PROFILE_URL_PATTERN = re.compile(
    r"^https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/([a-zA-Z0-9_-]+)/?$",
    re.IGNORECASE,
)


class ProfileResolver:
    def __init__(self, client: LinkedInClient | None = None) -> None:
        self.client = client or LinkedInClient()

    @staticmethod
    def extract_public_identifier(raw_url: str) -> tuple[str, str]:
        """Validates and extracts vanity handle (public identifier) from a LinkedIn URL."""
        if not raw_url or not isinstance(raw_url, str):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "MISSING_URL_PARAMETER",
                    "message": "Profile URL is required and must be a non-empty string.",
                },
            )

        trimmed_url = raw_url.strip()
        match = PROFILE_URL_PATTERN.match(trimmed_url)
        if not match:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail={
                    "code": "MALFORMED_PROFILE_URL",
                    "message": (
                        "Provided URL is not a valid LinkedIn profile URL. "
                        "Example format: https://www.linkedin.com/in/username/"
                    ),
                },
            )

        public_identifier = match.group(1)
        normalized_url = f"https://www.linkedin.com/in/{public_identifier}/"
        return public_identifier, normalized_url

    async def resolve_profile(self, raw_url: str) -> LinkedInProfileData:
        """Fetches full profile data using LinkedIn's active Voyager GraphQL endpoint."""
        public_identifier, normalized_url = self.extract_public_identifier(raw_url)
        logger.info(f"Resolving LinkedIn profile for identifier: {public_identifier}")

        endpoints = [
            (
                "/identity/dash/profiles",
                {
                    "q": "memberIdentity",
                    "memberIdentity": public_identifier,
                    "decorationId": "com.linkedin.voyager.dash.deco.identity.profile.FullProfileWithEntities-93",
                },
            ),
            (
                "/identity/dash/profiles",
                {
                    "q": "memberIdentity",
                    "memberIdentity": public_identifier,
                    "decorationId": "com.linkedin.voyager.dash.deco.identity.profile.FullProfile-91",
                },
            ),
            (
                f"/identity/profiles/{public_identifier}/profileView",
                None,
            ),
            (
                f"/identity/profiles/{public_identifier}",
                None,
            ),
        ]

        last_exc: HTTPException | None = None
        for endpoint, params in endpoints:
            try:
                raw = await self.client.get(endpoint, params=params)
                logger.info(f"Got 200 from endpoint: {endpoint}")
                logger.debug(f"Raw response keys: {list(raw.keys())} | included count: {len(raw.get('included', raw.get('elements', [])))}")
                return transform_linkedin_profile(raw, public_identifier, normalized_url)
            except HTTPException as exc:
                last_exc = exc
                if exc.status_code == status.HTTP_404_NOT_FOUND:
                    logger.info(f"Endpoint {endpoint} returned 404/410, trying next...")
                    continue
                raise exc

        raise last_exc
