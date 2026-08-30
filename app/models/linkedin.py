from typing import Any, Generic, TypeVar
from pydantic import BaseModel, Field

T = TypeVar("T")


class ProfileRequest(BaseModel):
    url: str = Field(
        ...,
        description="LinkedIn profile URL (e.g. https://www.linkedin.com/in/username/)",
        examples=["https://www.linkedin.com/in/satya-nadella/"],
    )


class ExperienceEntry(BaseModel):
    company: str
    title: str
    employmentType: str | None = None
    location: str | None = None
    startDate: str | None = None
    endDate: str | None = None
    isCurrent: bool = False
    description: str | None = None


class EducationEntry(BaseModel):
    school: str
    degree: str | None = None
    fieldOfStudy: str | None = None
    startDate: str | None = None
    endDate: str | None = None


class CertificationEntry(BaseModel):
    name: str
    issuingOrganization: str | None = None
    issueDate: str | None = None
    credentialUrl: str | None = None


class LanguageEntry(BaseModel):
    name: str
    proficiency: str | None = None


class ProjectEntry(BaseModel):
    name: str
    description: str | None = None
    url: str | None = None
    startDate: str | None = None
    endDate: str | None = None


class PublicationEntry(BaseModel):
    title: str
    publisher: str | None = None
    date: str | None = None
    url: str | None = None


class HonorEntry(BaseModel):
    title: str
    issuer: str | None = None
    date: str | None = None
    description: str | None = None


class VolunteerEntry(BaseModel):
    organization: str
    role: str | None = None
    cause: str | None = None
    startDate: str | None = None
    endDate: str | None = None
    description: str | None = None


class OrganizationEntry(BaseModel):
    name: str
    role: str | None = None
    startDate: str | None = None
    endDate: str | None = None


class FeaturedPostEntry(BaseModel):
    title: str | None = None
    url: str


class RecommendationEntry(BaseModel):
    author: str | None = None
    text: str | None = None
    type: str | None = None


class ProfileExtras(BaseModel):
    recommendations: list[RecommendationEntry] = Field(default_factory=list)
    projects: list[ProjectEntry] = Field(default_factory=list)
    publications: list[PublicationEntry] = Field(default_factory=list)
    honorsAndAwards: list[HonorEntry] = Field(default_factory=list)
    volunteerExperience: list[VolunteerEntry] = Field(default_factory=list)
    courses: list[str] = Field(default_factory=list)
    organizations: list[OrganizationEntry] = Field(default_factory=list)
    featuredPosts: list[FeaturedPostEntry] = Field(default_factory=list)
    connectionCount: int | None = None
    followerCount: int | None = None


class ProfileMeta(BaseModel):
    partial: bool = False
    missingFields: list[str] = Field(default_factory=list)


class LinkedInProfileData(BaseModel):
    profileUrl: str
    publicIdentifier: str
    name: str
    headline: str
    location: str
    about: str
    profileImageUrl: str | None = None
    bannerImageUrl: str | None = None
    experience: list[ExperienceEntry] = Field(default_factory=list)
    education: list[EducationEntry] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    certifications: list[CertificationEntry] = Field(default_factory=list)
    languages: list[LanguageEntry] = Field(default_factory=list)
    extras: ProfileExtras = Field(default_factory=ProfileExtras)
    fetchedAt: str
    meta: ProfileMeta


class ApiSuccessResponse(BaseModel, Generic[T]):
    success: bool = True
    data: T


class ApiErrorDetail(BaseModel):
    code: str
    message: str
    details: Any | None = None


class ApiErrorResponse(BaseModel):
    success: bool = False
    error: ApiErrorDetail
