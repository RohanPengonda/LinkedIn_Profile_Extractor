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
        # Explicit cookies supplied at runtime (e.g. via the Web UI), highest priority.
        self._explicit_session: SessionData | None = None

    def set_explicit_session(self, li_at: str, jsessionid: str | None = None) -> SessionData:
        """Stores user-provided li_at (and optional jsessionid) for use by subsequent requests.

        These take priority over browser/.env cookies. Pass empty li_at to keep existing.
        """
        li_at = (li_at or "").strip()
        jsessionid = (jsessionid or "").strip()
        jsessionid_raw = jsessionid or f'"ajax:{int(time.time() * 1000)}"'
        formatted_jsessionid = (
            jsessionid_raw if jsessionid_raw.startswith('"') else f'"{jsessionid_raw}"'
        )
        session = SessionData(
            li_at=li_at,
            jsessionid=formatted_jsessionid,
            csrf_token=self._clean_csrf_token(jsessionid_raw),
            obtained_at=time.time(),
        )
        # Only adopt the explicit session if it actually provides a usable li_at.
        if li_at:
            self._explicit_session = session
            self._current_session = session
            logger.info("[LinkedInClient] User-provided LinkedIn cookie stored for the current session.")
        return session

    def clear_explicit_session(self) -> None:
        """Clears any user-provided cookie override (falls back to browser/.env)."""
        self._explicit_session = None
        self._current_session = None
        logger.info("[LinkedInClient] User-provided LinkedIn cookie cleared.")

    @property
    def has_explicit_session(self) -> bool:
        return self._explicit_session is not None and bool(self._explicit_session.li_at)

    @staticmethod
    def _clean_csrf_token(jsessionid: str) -> str:
        """Strips surrounding double quotes if present to derive csrf-token header."""
        return jsessionid.strip('"').strip("'").strip()

    async def _delay_with_jitter(self, min_ms: int = 150, max_ms: int = 400) -> None:
        """Asynchronous delay with randomized jitter to simulate human browser timing."""
        delay = random.uniform(min_ms / 1000.0, max_ms / 1000.0)
        await asyncio.sleep(delay)

    @staticmethod
    def _parse_set_cookie_headers(headers) -> dict[str, str]:
        """Parses Set-Cookie headers into a dict, extracting the raw cookie name=value pairs.

        Handles the case where multiple Set-Cookie headers are joined by a newline
        (httpx exposes them that way) and strips expiry/path flags.
        """
        raw_value = headers.get("set-cookie", "")
        cookies: dict[str, str] = {}
        for segment in raw_value.split("\n"):
            segment = segment.strip()
            if not segment:
                continue
            # The first ';' separates the name=value from the attributes
            first_piece = segment.split(";", 1)[0].strip()
            if "=" in first_piece:
                name, value = first_piece.split("=", 1)
                cookies[name.strip()] = value.strip()
        return cookies

    def _apply_rotated_cookies(self, set_cookie_cookies: dict[str, str]) -> bool:
        """Updates the current in-memory session with freshly-rotated li_at / JSESSIONID.

        LinkedIn rotates the li_at (and sometimes JSESSIONID) on many responses; failing
        to persist the rotated value causes the very next request to 401. Returns True if
        the stored session changed.

        The rotated values are written back to BOTH the current session and the explicit
        user-provided session (when set), so a Web-UI-supplied cookie stays fresh across
        consecutive requests instead of silently reverting to a stale li_at.
        """
        if self._current_session is None:
            return False

        changed = False
        lsid = set_cookie_cookies.get("li_at")
        jid = set_cookie_cookies.get("JSESSIONID")

        if lsid and lsid != self._current_session.li_at:
            self._current_session.li_at = lsid
            changed = True

        if jid:
            formatted_jid = jid if jid.startswith('"') else f'"{jid}"'
            if formatted_jid != self._current_session.jsessionid:
                self._current_session.jsessionid = formatted_jid
                self._current_session.csrf_token = self._clean_csrf_token(jid)
                changed = True

        if changed:
            # Mirror the rotated credentials into the explicit session (if any) so the
            # highest-priority source stays in sync and subsequent requests reuse the
            # fresh li_at rather than the stale original.
            if self._explicit_session is not None:
                self._explicit_session.li_at = self._current_session.li_at
                self._explicit_session.jsessionid = self._current_session.jsessionid
                self._explicit_session.csrf_token = self._current_session.csrf_token
            logger.info("[LinkedInClient] Session cookies rotated successfully; session self-refreshed.")
        return changed

    def _force_new_session(self) -> None:
        """Invalidates the cached session so the next call re-reads credentials (esp. from browser)."""
        self._current_session = None

    async def get_session(self) -> SessionData:
        """Obtains active session credentials.

        Resolution order (highest to lowest priority):
          1. User-provided cookie supplied at runtime (via Web UI).
          2. Live cookies read from a logged-in browser (if readable) — but only when the
             browser cookie source is enabled (LINKEDIN_USE_BROWSER_COOKIES) or when no
             env cookie is configured.
          3. LINKEDIN_LI_AT / LINKEDIN_JSESSIONID from .env.
          4. Automated login fallback (LINKEDIN_EMAIL / LINKEDIN_PASSWORD).
        """
        if self._current_session is not None:
            return self._current_session

        settings = get_settings()

        # Tier 1: runtime user-provided cookies (highest priority).
        if self._explicit_session is not None and self._explicit_session.li_at:
            self._current_session = self._explicit_session
            logger.info("[LinkedInClient] Using user-provided LinkedIn cookie (set via Web UI).")
            return self._current_session

        # Tier 2 & 3: browser or .env cookie.
        li_at = settings.linkedin_li_at.strip() if settings.linkedin_li_at else None
        env_jsessionid = settings.linkedin_jsessionid
        browser_primary = settings.use_browser_cookies
        jsessionid_from_browser = None

        if browser_primary:
            li_at_from_browser, jsessionid_from_browser = read_linkedin_cookies_from_browser()
            if li_at_from_browser:
                li_at = li_at_from_browser
                logger.info("Using LinkedIn cookies read directly from the browser (li_at + JSESSIONID).")

        if not li_at and not browser_primary:
            li_at, jsessionid_from_browser = read_linkedin_cookies_from_browser()

        if li_at:
            jsessionid_raw = (
                (env_jsessionid if not browser_primary else None)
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

        # Tier 4: Login-Flow Fallback
        if settings.linkedin_email and settings.linkedin_password:
            return await self._perform_login_flow()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"code": "CONFIG_MISSING_CREDENTIALS", "message": "No LinkedIn credentials found. Set LINKEDIN_LI_AT in .env, log into LinkedIn in Chrome/Edge, or add cookies in the Web UI."},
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
        session_refreshed = False

        while attempts < max_attempts:
            attempts += 1
            try:
                async with httpx.AsyncClient(timeout=15.0, follow_redirects=False) as client:
                    response = await client.get(url, headers=headers, params=params)

                # Capture any rotated session cookies BEFORE evaluating status, so the
                # stored session stays fresh even when a request succeeds.
                set_cookie_cookies = self._parse_set_cookie_headers(response.headers)
                if set_cookie_cookies:
                    self._apply_rotated_cookies(set_cookie_cookies)

                if response.status_code == 200:
                    return response.json()

                logger.error(f"LinkedIn HTTP {response.status_code} | URL: {url} | Body: {response.text[:500]}")

                # Session Expiration (401 / 403 / 302 redirect to login)
                if response.status_code in (302, 401, 403):
                    # Try ONE self-refresh (re-read fresh cookies from browser / env) and retry
                    # before surfacing the expiry error — rotates the session automatically.
                    if not session_refreshed:
                        logger.warning(
                            f"LinkedIn returned HTTP {response.status_code}. "
                            "Refreshing session (re-reading cookies) and retrying once..."
                        )
                        session_refreshed = True
                        self._force_new_session()
                        session = await self.get_session()
                        # Rebuild headers with the refreshed session credentials.
                        headers["csrf-token"] = session.csrf_token
                        headers["Cookie"] = f"li_at={session.li_at}; JSESSIONID={session.jsessionid}"
                        await asyncio.sleep(1.0)
                        continue

                    logger.warning(f"LinkedIn returned HTTP {response.status_code}. Clearing cached session.")
                    self._force_new_session()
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


# Shared singleton client used across controllers/routes so that cookies set via the
# Web UI are visible to the same instance that performs profile resolution.
shared_client = LinkedInClient()
