import asyncio

import httpx
import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.main import app
from app.services.linkedin.profile_resolver import ProfileResolver
from app.services.linkedin.transformer import transform_linkedin_profile
from app.services.linkedin.linkedin_client import LinkedInClient, shared_client
from app.models.linkedin import LinkedInProfileData

client = TestClient(app)


class _FakeResponse:
    def __init__(self, status_code=200, json_data=None, headers=None, text=""):
        self.status_code = status_code
        self._json = json_data
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._json


async def _no_delay(*args, **kwargs):
    pass


def test_get_captures_rotated_li_at(monkeypatch):
    """LinkedIn rotates li_at via Set-Cookie; the client must adopt it for the next request."""
    client_ = LinkedInClient()
    client_.set_explicit_session("OLD_LI_AT", "ajax:old")

    async def fake_get(self_, url, **kwargs):
        return _FakeResponse(
            status_code=200,
            json_data={"ok": True},
            headers={"set-cookie": "li_at=NEW_LI_AT; Path=/; Secure; HttpOnly\nother=value; Path=/"},
        )

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr(LinkedInClient, "_delay_with_jitter", _no_delay)
    monkeypatch.setattr(asyncio, "sleep", _no_delay)

    result = asyncio.run(client_.get("/identity/profiles/test/id"))
    assert result == {"ok": True}
    assert client_._current_session.li_at == "NEW_LI_AT"
    # Rotated li_at must also be mirrored into the explicit session so the next
    # request (which prefers the explicit source) reuses the fresh value.
    assert client_._explicit_session.li_at == "NEW_LI_AT"


def test_get_401_raises_session_expired(monkeypatch):
    """A 401 response must surface LINKEDIN_SESSION_EXPIRED (after one refresh retry)."""
    client_ = LinkedInClient()
    client_.set_explicit_session("OLD_LI_AT", "ajax:old")

    calls = {"n": 0}

    async def fake_get(self_, url, **kwargs):
        calls["n"] += 1
        return _FakeResponse(status_code=401, text="unauthorized")

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr(LinkedInClient, "_delay_with_jitter", _no_delay)
    monkeypatch.setattr(asyncio, "sleep", _no_delay)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(client_.get("/identity/profiles/test/id"))

    assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED
    assert exc_info.value.detail["code"] == "LINKEDIN_SESSION_EXPIRED"
    # One initial request + one refresh retry, then raise.
    assert calls["n"] >= 2


def test_get_404_raises_profile_not_found(monkeypatch):
    """A 404 response must surface PROFILE_NOT_FOUND."""
    client_ = LinkedInClient()
    client_.set_explicit_session("OLD_LI_AT", "ajax:old")

    async def fake_get(self_, url, **kwargs):
        return _FakeResponse(status_code=404, text="not found")

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr(LinkedInClient, "_delay_with_jitter", _no_delay)
    monkeypatch.setattr(asyncio, "sleep", _no_delay)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(client_.get("/identity/profiles/test/id"))

    assert exc_info.value.status_code == status.HTTP_404_NOT_FOUND
    assert exc_info.value.detail["code"] == "PROFILE_NOT_FOUND"


def test_get_429_raises_rate_limited(monkeypatch):
    """Persistent 429 responses (after retries) must surface LINKEDIN_RATE_LIMITED."""
    client_ = LinkedInClient()
    client_.set_explicit_session("OLD_LI_AT", "ajax:old")

    async def fake_get(self_, url, **kwargs):
        return _FakeResponse(status_code=429, text="rate limited")

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    monkeypatch.setattr(LinkedInClient, "_delay_with_jitter", _no_delay)
    monkeypatch.setattr(asyncio, "sleep", _no_delay)

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(client_.get("/identity/profiles/test/id"))

    assert exc_info.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert exc_info.value.detail["code"] == "LINKEDIN_RATE_LIMITED"


def test_ui_root_endpoint():
    """Verify GET / serves the interactive HTML Web UI."""
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "LinkedIn Voyager Extractor" in response.text


def test_health_endpoint():
    """Verify GET /health returns 200 OK and expected envelope."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert "timestamp" in data
    assert "authConfigured" in data


def test_url_extraction_valid():
    """Verify vanity handle extraction for valid LinkedIn URLs."""
    resolver = ProfileResolver()
    pub_id, norm_url = resolver.extract_public_identifier("https://www.linkedin.com/in/satya-nadella/")
    assert pub_id == "satya-nadella"
    assert norm_url == "https://www.linkedin.com/in/satya-nadella/"


def test_url_extraction_invalid():
    """Verify invalid LinkedIn URLs raise 400 Bad Request HTTPException."""
    resolver = ProfileResolver()
    with pytest.raises(HTTPException) as exc_info:
        resolver.extract_public_identifier("https://google.com/search")

    assert exc_info.value.status_code == status.HTTP_400_BAD_REQUEST
    assert exc_info.value.detail["code"] == "MALFORMED_PROFILE_URL"


def test_post_profile_invalid_url_returns_400():
    """Verify POST /api/profile with invalid URL returns HTTP 400."""
    response = client.post("/api/profile", json={"url": "https://invalid-url.com"})
    assert response.status_code == 400
    json_data = response.json()
    assert json_data["success"] is False
    assert json_data["error"]["code"] == "MALFORMED_PROFILE_URL"


def test_set_and_clear_cookie_endpoints():
    """Verify user-provided li_at cookie can be stored and cleared via the API."""
    # Set a cookie
    res = client.post(
        "/api/cookie",
        json={"li_at": "AQED_TEST_LI_AT_VALUE", "jsessionid": "ajax:1234567890"},
    )
    assert res.status_code == 200
    data = res.json()
    assert data["success"] is True
    assert data["data"]["liAtSet"] is True

    # Confirm the shared client holds the explicit session.
    assert shared_client.has_explicit_session is True
    assert shared_client._explicit_session.li_at == "AQED_TEST_LI_AT_VALUE"

    # Clear it
    res = client.delete("/api/cookie")
    assert res.status_code == 200
    assert res.json()["success"] is True
    assert shared_client.has_explicit_session is False


def test_set_cookie_requires_li_at():
    """Verify POST /api/cookie without li_at returns a validation error (400)."""
    res = client.post("/api/cookie", json={})
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "VALIDATION_ERROR"



def test_voyager_transformer_mapping():
    """Verify raw Voyager API JSON payload is accurately mapped into LinkedInProfileData Pydantic model."""
    mock_payload = {
        "included": [
            {
                "$type": "com.linkedin.voyager.identity.profile.Profile",
                "publicIdentifier": "satya-nadella",
                "firstName": "Satya",
                "lastName": "Nadella",
                "headline": "Chairman and CEO at Microsoft",
                "locationName": "Redmond, Washington, United States",
                "summary": "Chief Executive Officer of Microsoft.",
                "picture": {
                    "vectorImage": {
                        "rootUrl": "https://media.licdn.com/dms/image/v2/",
                        "artifacts": [{"fileIdentifyingUrlPath": "profile-picture.jpg"}],
                    }
                },
                "backgroundImage": {
                    "vectorImage": {
                        "rootUrl": "https://media.licdn.com/dms/image/v2/",
                        "artifacts": [{"fileIdentifyingUrlPath": "banner-picture.jpg"}],
                    }
                },
            },
            {
                "$type": "com.linkedin.voyager.identity.profile.Position",
                "title": "Chairman and CEO",
                "companyName": "Microsoft",
                "locationName": "Redmond, WA",
                "timePeriod": {"startDate": {"year": 2014, "month": 2}},
                "isCurrent": True,
                "description": "Leading Microsoft Corporation.",
            },
            {
                "$type": "com.linkedin.voyager.identity.profile.Education",
                "schoolName": "University of Wisconsin-Milwaukee",
                "degreeName": "Master of Science",
                "fieldOfStudy": "Computer Science",
                "timePeriod": {"startDate": {"year": 1988}, "endDate": {"year": 1990}},
            },
            {
                "$type": "com.linkedin.voyager.identity.profile.Skill",
                "name": "Cloud Computing",
            },
            {
                "$type": "com.linkedin.voyager.identity.profile.Certification",
                "name": "Executive Leadership",
                "authority": "Microsoft",
            },
            {
                "$type": "com.linkedin.voyager.identity.profile.Language",
                "name": "English",
                "proficiency": "Native or bilingual",
            },
        ]
    }

    result = transform_linkedin_profile(mock_payload, "satya-nadella", "https://www.linkedin.com/in/satya-nadella/")

    assert isinstance(result, LinkedInProfileData)
    assert result.name == "Satya Nadella"
    assert result.headline == "Chairman and CEO at Microsoft"
    assert result.location == "Redmond, Washington, United States"
    assert result.about == "Chief Executive Officer of Microsoft."
    assert result.profileImageUrl == "https://media.licdn.com/dms/image/v2/profile-picture.jpg"
    assert result.bannerImageUrl == "https://media.licdn.com/dms/image/v2/banner-picture.jpg"
    assert len(result.experience) == 1
    assert result.experience[0].company == "Microsoft"
    assert result.experience[0].isCurrent is True
    assert len(result.education) == 1
    assert result.education[0].school == "University of Wisconsin-Milwaukee"
    assert "Cloud Computing" in result.skills
    assert len(result.certifications) == 1
    assert len(result.languages) == 1
    assert result.meta.partial is False
