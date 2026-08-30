import pytest
from fastapi import HTTPException, status
from fastapi.testclient import TestClient

from app.main import app
from app.services.linkedin.profile_resolver import ProfileResolver
from app.services.linkedin.transformer import transform_linkedin_profile
from app.models.linkedin import LinkedInProfileData

client = TestClient(app)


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
