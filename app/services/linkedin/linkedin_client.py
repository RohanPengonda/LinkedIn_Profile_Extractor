import asyncio
import logging
import random
import time
from dataclasses import dataclass
import httpx
from fastapi import HTTPException, status
from app.config import get_settings
from app.services.linkedin.cookie_reader import read_linkedin_cookies_from_browser

logger = logging.getLogger(__name__)


@dataclass
class SessionData:
    li_at: str
    jsessionid: str
    csrf_token: str
    obtained_at: float


class LinkedInClient:
    def __init__(self) -> None:
        self.base_url = "https://www.linkedin.com/voyager/api"
        self._current_session: SessionData | None = None
        self._authenticating_lock = asyncio.Lock()

    @staticmethod
    def _clean_csrf_token(jsessionid: str) -> str:
        """Strips surrounding double quotes if present to derive csrf-token header."""
        return jsessionid.strip('"').strip("'").strip()

    async def _delay_with_jitter(self, min_ms: int = 150, max_ms: int = 400) -> None:
        """Asynchronous delay with randomized jitter to simulate human browser timing."""
        delay = random.uniform(min_ms / 1000.0, max_ms / 1000.0)
        await asyncio.sleep(delay)

    async def get_session(self) -> SessionData:
        """Obtains active session credentials. Prefers cookie injection, falls back to login flow."""
        if self._current_session is not None:
            return self._current_session

        settings = get_settings()

        # Mode 1: Cookie from .env
        li_at = settings.linkedin_li_at.strip() if settings.linkedin_li_at else None
        jsessionid_from_browser = None

        # Mode 2: Auto-read from browser if not in .env
        if not li_at:
            li_at, jsessionid_from_browser = read_linkedin_cookies_from_browser()

        if li_at:
            jsessionid_raw = (
                settings.linkedin_jsessionid
                or jsessionid_from_browser
                or f'"ajax:{int(time.time() * 1000)}"'
            )
            csrf_token = self._clean_csrf_token(jsessionid_raw)
            formatted_jsessionid = (
                jsessionid_raw if jsessionid_raw.startswith('"') else f'"{jsessionid_raw}"'
            )
            self._current_session = SessionData(
                li_at=li_at.strip(),
                jsessionid=formatted_jsessionid,
                csrf_token=csrf_token,
                obtained_at=time.time(),
            )
            logger.info("Configured active LinkedIn session using cookie-injection mode.")
            return self._current_session

        # Mode 3: Login-Flow Fallback
        if settings.linkedin_email and settings.linkedin_password:
            return await self._perform_login_flow()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "CONFIG_MISSING_CREDENTIALS", "message": "No LinkedIn credentials found. Set LINKEDIN_LI_AT in .env or log into LinkedIn in Chrome/Edge."},
        )

    async def _perform_login_flow(self) -> SessionData:
        """Executes automated login fallback when li_at cookie is not provided."""
        async with self._authenticating_lock:
            if self._current_session is not None:
                return self._current_session

            settings = get_settings()
            logger.info("Executing automated LinkedIn login fallback flow...")

            user_agent = (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )

            async with httpx.AsyncClient(follow_redirects=True, timeout=15.0) as client:
                # Step 1: Initial GET to obtain cookies & JSESSIONID
                init_res = await client.get("https://www.linkedin.com/login", headers={"User-Agent": user_agent})

                jsessionid = f'"ajax:{int(time.time() * 1000)}"'
                for cookie_name, cookie_val in init_res.cookies.items():
                    if cookie_name.upper() == "JSESSIONID":
                        jsessionid = cookie_val

                csrf_token = self._clean_csrf_token(jsessionid)

                # Step 2: POST credentials
                login_payload = {
                    "session_key": settings.linkedin_email,
                    "session_password": settings.linkedin_password,
                    "JSESSIONID": jsessionid,
                }
                headers = {
                    "Content-Type": "application/x-www-form-urlencoded",
                    "User-Agent": user_agent,
                    "csrf-token": csrf_token,
                    "Cookie": f"JSESSIONID={jsessionid}",
                }

                auth_res = await client.post(
                    "https://www.linkedin.com/uas/authenticate",
                    data=login_payload,
                    headers=headers,
                )

                body_text = auth_res.text.lower()

                # Check for security challenges
                if (
                    auth_res.status_code == 403
                    or "captcha" in body_text
                    or "checkpoint" in body_text
                    or "two-step" in body_text
                    or "challenge" in body_text
                ):
                    logger.warning("Automated login was challenged with CAPTCHA/2FA by LinkedIn.")
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail={
                            "code": "LINKEDIN_LOGIN_CHALLENGED",
                            "message": (
                                "Automated LinkedIn login was challenged with a CAPTCHA, 2FA, or Security Checkpoint. "
                                "Automated solving is disallowed. Please configure a manually-obtained LINKEDIN_LI_AT "
                                "cookie in your environment variables instead."
                            ),
                        },
                    )

                li_at_cookie = auth_res.cookies.get("li_at")
                if not li_at_cookie:
                    for k, v in auth_res.cookies.items():
                        if k.lower() == "li_at":
                            li_at_cookie = v

                if not li_at_cookie:
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail={
                            "code": "LINKEDIN_AUTH_FAILED",
                            "message": "Automated login failed to retrieve session cookie (li_at). Check credentials.",
                        },
                    )

                final_jsessionid = auth_res.cookies.get("JSESSIONID", jsessionid)
                final_csrf = self._clean_csrf_token(final_jsessionid)

                self._current_session = SessionData(
                    li_at=li_at_cookie,
                    jsessionid=(
                        final_jsessionid if final_jsessionid.startswith('"') else f'"{final_jsessionid}"'
                    ),
                    csrf_token=final_csrf,
                    obtained_at=time.time(),
                )
                logger.info("Automated login fallback succeeded; session cached in memory.")
                return self._current_session

    async def get(self, endpoint: str, params: dict[str, str] | None = None) -> dict:
        """Makes an authenticated GET request to LinkedIn Voyager API with jitter and retries."""
        session = await self.get_session()
        await self._delay_with_jitter(1500, 4000)

        url = f"{self.base_url.rstrip('/')}/{endpoint.lstrip('/')}"
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/vnd.linkedin.normalized+json+2.0, application/json",
            "Accept-Language": "en-US,en;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "x-restli-protocol-version": "2.0.0",
            "x-li-lang": "en_US",
            "x-li-track": '{"clientVersion":"1.13.1","mpVersion":"1.13.1","osName":"web","timezoneOffset":5.5,"timezone":"Asia/Calcutta","mpName":"voyager-web","displayDensity":1,"displayWidth":1920,"displayHeight":1080}',
            "x-li-page-instance": "urn:li:page:d_flagship3_profile_view_base",
            "csrf-token": session.csrf_token,
            "Cookie": f"li_at={session.li_at}; JSESSIONID={session.jsessionid}",
            "Referer": "https://www.linkedin.com/feed/",
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "same-origin",
        }

        attempts = 0
        max_attempts = 3
        last_exception = None

        while attempts < max_attempts:
            attempts += 1
            try:
                async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
                    response = await client.get(url, headers=headers, params=params)

                if response.status_code == 200:
                    return response.json()

                logger.error(f"LinkedIn HTTP {response.status_code} | URL: {url} | Body: {response.text[:500]}")

                # Session Expiration (401 / 403 / 302 redirect to login)
                if response.status_code in (302, 401, 403):
                    logger.warning(f"LinkedIn returned HTTP {response.status_code}. Clearing cached session.")
                    self._current_session = None
                    raise HTTPException(
                        status_code=status.HTTP_401_UNAUTHORIZED,
                        detail={
                            "code": "LINKEDIN_SESSION_EXPIRED",
                            "message": "LinkedIn session is invalid or expired. Provide an updated LINKEDIN_LI_AT cookie.",
                        },
                    )

                # Profile Not Found (404) or Endpoint Gone (410)
                if response.status_code in (404, 410):
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail={
                            "code": "PROFILE_NOT_FOUND",
                            "message": "LinkedIn profile not found or this endpoint is no longer available.",
                        },
                    )

                # Rate Limited (429) & Upstream 5xx errors
                if response.status_code in (429, 500, 502, 503, 504) and attempts < max_attempts:
                    delay = (2**attempts) + random.uniform(0.1, 0.5)
                    logger.warning(
                        f"Received HTTP {response.status_code} from Voyager API. Retrying in {delay:.2f}s "
                        f"(Attempt {attempts}/{max_attempts})..."
                    )
                    await asyncio.sleep(delay)
                    continue

                if response.status_code == 429:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail={
                            "code": "LINKEDIN_RATE_LIMITED",
                            "message": "Rate limited by LinkedIn Voyager API (HTTP 429). Try again later.",
                        },
                    )

                raise HTTPException(
                    status_code=(
                        status.HTTP_502_BAD_GATEWAY
                        if response.status_code >= 500
                        else status.HTTP_500_INTERNAL_SERVER_ERROR
                    ),
                    detail={
                        "code": "LINKEDIN_UPSTREAM_ERROR",
                        "message": f"Upstream LinkedIn Voyager API returned HTTP {response.status_code}.",
                    },
                )

            except httpx.RequestError as exc:
                last_exception = exc
                if attempts < max_attempts:
                    await asyncio.sleep(1.0)
                    continue
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail={
                        "code": "LINKEDIN_CONNECTION_ERROR",
                        "message": f"Failed to connect to LinkedIn Voyager API: {str(exc)}",
                    },
                )

        if last_exception:
            raise last_exception
