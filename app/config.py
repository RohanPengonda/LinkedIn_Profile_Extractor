import os
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from fastapi import HTTPException, status


class Settings(BaseSettings):
    port: int = 8000
    environment: str = "development"
    linkedin_li_at: str | None = None
    linkedin_jsessionid: str | None = None
    linkedin_email: str | None = None
    linkedin_password: str | None = None
    rate_limit_max: int = 60
    rate_limit_window_seconds: int = 900
    use_browser_cookies: bool = Field(
        default=False, validation_alias="LINKEDIN_USE_BROWSER_COOKIES"
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache()
def get_settings() -> Settings:
    return Settings()


def has_linkedin_auth() -> bool:
    settings = get_settings()
    has_cookie = bool(settings.linkedin_li_at and settings.linkedin_li_at.strip())
    has_login = bool(
        settings.linkedin_email
        and settings.linkedin_email.strip()
        and settings.linkedin_password
        and settings.linkedin_password.strip()
    )
    return has_cookie or has_login


def assert_linkedin_auth_available() -> None:
    if not has_linkedin_auth():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "CONFIG_MISSING_CREDENTIALS",
                "message": (
                    "LinkedIn authentication credentials are missing. Please configure "
                    "LINKEDIN_LI_AT (cookie injection mode) or LINKEDIN_EMAIL and "
                    "LINKEDIN_PASSWORD (login fallback mode) in your environment variables."
                ),
            },
        )
