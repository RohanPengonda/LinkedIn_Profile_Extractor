import logging
from datetime import datetime, timezone
from typing import Any
from app.models.linkedin import (
    LinkedInProfileData,
    ExperienceEntry,
    EducationEntry,
    CertificationEntry,
    LanguageEntry,
    ProfileExtras,
    ProfileMeta,
    ProjectEntry,
    PublicationEntry,
    HonorEntry,
    VolunteerEntry,
)

logger = logging.getLogger(__name__)


def extract_image_url(image_obj: Any) -> str | None:
    if not image_obj:
        return None
    if isinstance(image_obj, str):
        return image_obj
    if isinstance(image_obj, dict):
        # Dash format: displayImageReference.vectorImage
        ref = image_obj.get("displayImageReference")
        if ref:
            return extract_image_url(ref)
        vector = (
            image_obj.get("vectorImage")
            or image_obj.get("comLinkedinVoyagerCommonVectorImage")
            or image_obj
        )
        if isinstance(vector, dict):
            root_url = vector.get("rootUrl")
            artifacts = vector.get("artifacts") or []
            if root_url and artifacts:
                # Use highest resolution (largest width)
                best = max(artifacts, key=lambda a: a.get("width", 0))
                path = best.get("fileIdentifyingUrlPathSegment") or best.get("fileIdentifyingUrlPath", "")
                return f"{root_url}{path}"
        if image_obj.get("displayImage"):
            return extract_image_url(image_obj.get("displayImage"))
    return None


def format_date(date_obj: Any) -> str | None:
    if not date_obj:
        return None
    if isinstance(date_obj, str):
        return date_obj
    if isinstance(date_obj, dict):
        year = date_obj.get("year")
        if not year:
            return None
        month = date_obj.get("month")
        return f"{year}-{int(month):02d}" if month else str(year)
    return None


def _get_elements(obj: Any) -> list:
    if isinstance(obj, dict):
        return obj.get("elements") or []
    return []


def _included_by_type(included: list, type_suffixes: str | list[str]) -> list[dict]:
    """Returns dict entries from the top-level `included` array whose `$type` ends with one
    of the given suffixes (e.g. "Position", "Education", "Skill"). Handles the flat, legacy
    Voyager format where profile sections are standalone objects in the same array."""
    suffixes = [type_suffixes] if isinstance(type_suffixes, str) else type_suffixes
    result: list[dict] = []
    for item in included:
        if not isinstance(item, dict):
            continue
        type_name = item.get("$type") or ""
        if any(type_name.endswith(suffix) for suffix in suffixes):
            result.append(item)
    return result


def _parse_date_range(obj: dict) -> tuple[str | None, str | None, bool]:
    """Returns (startDate, endDate, isCurrent) from a dateRange or timePeriod object."""
    # Dash uses dateRange with start/end keys
    dr = obj.get("dateRange") or obj.get("timePeriod") or {}
    start = format_date(dr.get("start") or dr.get("startDate"))
    end_obj = dr.get("end") or dr.get("endDate")
    end = format_date(end_obj)
    is_current = end_obj is None and bool(dr)
    return start, end, is_current


def transform_linkedin_profile(
    raw_response: dict[str, Any],
    public_identifier: str,
    profile_url: str,
) -> LinkedInProfileData:
    missing_fields: list[str] = []

    elements = raw_response.get("elements") if isinstance(raw_response.get("elements"), list) else []
    included = raw_response.get("included") if isinstance(raw_response.get("included"), list) else []

    profile_obj: dict = {}
    for item in elements + included:
        if item.get("publicIdentifier") == public_identifier or "profileSkills" in item or "profileEducations" in item:
            profile_obj = item
            break
    if not profile_obj:
        profile_obj = raw_response.get("profile") or raw_response.get("data") or raw_response

    # 1. Basic fields
    first_name = profile_obj.get("firstName") or (profile_obj.get("miniProfile") or {}).get("firstName") or ""
    last_name = profile_obj.get("lastName") or (profile_obj.get("miniProfile") or {}).get("lastName") or ""
    full_name = f"{first_name} {last_name}".strip() or profile_obj.get("name") or public_identifier
    if not full_name or full_name == public_identifier:
        missing_fields.append("name")

    headline = profile_obj.get("headline") or (profile_obj.get("miniProfile") or {}).get("headline") or ""
    if not headline:
        missing_fields.append("headline")

    # Dash: location is in geoLocation.countryCode or geoLocationName inside position
    location = (
        profile_obj.get("locationName")
        or profile_obj.get("geoLocationName")
        or (profile_obj.get("geoLocation") or {}).get("geo", {}).get("defaultLocalizedName")
        or (profile_obj.get("location") or {}).get("name")
        or (profile_obj.get("miniProfile") or {}).get("locationName")
        or ""
    )
    if not location:
        missing_fields.append("location")

    about = profile_obj.get("summary") or profile_obj.get("about") or ""
    if not about:
        missing_fields.append("about")

    # Dash: profilePicture.displayImageReference.vectorImage
    profile_image_url = (
        extract_image_url(profile_obj.get("profilePicture"))
        or extract_image_url(profile_obj.get("picture"))
        or extract_image_url((profile_obj.get("miniProfile") or {}).get("picture"))
    )
    if not profile_image_url:
        missing_fields.append("profileImageUrl")

    # Dash: backgroundPicture (not backgroundImage)
    banner_image_url = (
        extract_image_url(profile_obj.get("backgroundPicture"))
        or extract_image_url(profile_obj.get("backgroundImage"))
    )
    if not banner_image_url:
        missing_fields.append("bannerImageUrl")

    # 2. Experience — profilePositionGroups -> profilePositionInPositionGroup -> elements
    experience: list[ExperienceEntry] = []
    seen_exp: set[str] = set()

    raw_positions: list = []
    for group in _get_elements(profile_obj.get("profilePositionGroups")):
        raw_positions.extend(_get_elements(group.get("profilePositionInPositionGroup")))
    if not raw_positions:
        raw_positions = _get_elements(profile_obj.get("profileExperiences"))
    if not raw_positions:
        raw_positions = profile_obj.get("positions") or []
    if not raw_positions:
        raw_positions = _included_by_type(included, "Position")

    for pos in raw_positions:
        if not isinstance(pos, dict):
            continue
        company = (
            pos.get("companyName")
            or (pos.get("company") or {}).get("name")
            or "Unknown Company"
        )
        title = pos.get("title") or pos.get("role") or "Unknown Title"
        key = f"{company.lower()}|{title.lower()}"
        if key in seen_exp:
            continue
        seen_exp.add(key)

        start, end, is_current = _parse_date_range(pos)

        emp_type = pos.get("employmentType")
        employment_type = (
            emp_type.get("name") if isinstance(emp_type, dict) else emp_type
        )

        experience.append(ExperienceEntry(
            company=company,
            title=title,
            employmentType=employment_type,
            location=pos.get("locationName") or pos.get("geoLocationName"),
            startDate=start,
            endDate=None if is_current else end,
            isCurrent=is_current,
            description=pos.get("description"),
        ))
    if not experience:
        missing_fields.append("experience")

    # 3. Education — profileEducations.elements, dates in dateRange.start/end
    education: list[EducationEntry] = []
    seen_edu: set[str] = set()

    raw_edu = _get_elements(profile_obj.get("profileEducations")) or profile_obj.get("educations") or []
    if not raw_edu:
        raw_edu = _included_by_type(included, "Education")

    for edu in raw_edu:
        if not isinstance(edu, dict):
            continue
        school = edu.get("schoolName") or (edu.get("school") or {}).get("name") or "Unknown Institution"
        degree = edu.get("degreeName") or edu.get("degree") or ""
        key = f"{school.lower()}|{degree.lower()}"
        if key in seen_edu:
            continue
        seen_edu.add(key)
        start, end, _ = _parse_date_range(edu)
        education.append(EducationEntry(
            school=school,
            degree=degree or None,
            fieldOfStudy=edu.get("fieldOfStudy"),
            startDate=start,
            endDate=end,
        ))
    if not education:
        missing_fields.append("education")

    # 4. Skills — profileSkills.elements
    skills: list[str] = []
    handled_skills = _get_elements(profile_obj.get("profileSkills")) or profile_obj.get("skills") or []
    if not handled_skills:
        handled_skills = _included_by_type(included, "Skill")
    for skill in handled_skills:
        name = (
            skill if isinstance(skill, str)
            else (skill.get("name") or skill.get("nameV2") or (skill.get("skill") or {}).get("name"))
        )
        if name and name not in skills:
            skills.append(name)
    if not skills:
        missing_fields.append("skills")

    # 5. Certifications — profileCertifications.elements
    certifications: list[CertificationEntry] = []
    seen_cert: set[str] = set()
    raw_certs = _get_elements(profile_obj.get("profileCertifications")) or profile_obj.get("certifications") or []
    if not raw_certs:
        raw_certs = _included_by_type(included, "Certification")
    for cert in raw_certs:
        if not isinstance(cert, dict):
            continue
        cert_name = cert.get("name")
        if cert_name and cert_name.lower() not in seen_cert:
            seen_cert.add(cert_name.lower())
            start, _, _ = _parse_date_range(cert)
            certifications.append(CertificationEntry(
                name=cert_name,
                issuingOrganization=cert.get("authority") or cert.get("companyName") or cert.get("issuingOrganization"),
                issueDate=start,
                credentialUrl=cert.get("url") or cert.get("licenseNumber"),
            ))
    if not certifications:
        missing_fields.append("certifications")

    # 6. Languages — profileLanguages.elements
    languages: list[LanguageEntry] = []
    seen_lang: set[str] = set()
    raw_langs = _get_elements(profile_obj.get("profileLanguages")) or profile_obj.get("languages") or []
    if not raw_langs:
        raw_langs = _included_by_type(included, "Language")
    for lang in raw_langs:
        if not isinstance(lang, dict):
            continue
        lang_name = lang.get("name")
        if lang_name and lang_name.lower() not in seen_lang:
            seen_lang.add(lang_name.lower())
            languages.append(LanguageEntry(name=lang_name, proficiency=lang.get("proficiency")))
    if not languages:
        missing_fields.append("languages")

    # 7. Extras
    projects: list[ProjectEntry] = []
    raw_projects = _get_elements(profile_obj.get("profileProjects")) or _included_by_type(included, "Project")
    for proj in raw_projects:
        if not isinstance(proj, dict):
            continue
        proj_name = proj.get("title") or proj.get("name")
        if proj_name:
            start, end, _ = _parse_date_range(proj)
            projects.append(ProjectEntry(
                name=proj_name,
                description=proj.get("description"),
                url=proj.get("url"),
                startDate=start,
                endDate=end,
            ))

    publications: list[PublicationEntry] = []
    raw_pubs = _get_elements(profile_obj.get("profilePublications")) or _included_by_type(included, "Publication")
    for pub in raw_pubs:
        if not isinstance(pub, dict):
            continue
        pub_title = pub.get("name") or pub.get("title")
        if pub_title:
            start, _, _ = _parse_date_range(pub)
            publications.append(PublicationEntry(
                title=pub_title,
                publisher=pub.get("publisher"),
                date=start,
                url=pub.get("url"),
            ))

    honors: list[HonorEntry] = []
    raw_honors = _get_elements(profile_obj.get("profileHonors")) or _included_by_type(included, ["Honor", "Award"])
    for honor in raw_honors:
        if not isinstance(honor, dict):
            continue
        honor_title = honor.get("title") or honor.get("name")
        if honor_title:
            start, _, _ = _parse_date_range(honor)
            honors.append(HonorEntry(
                title=honor_title,
                issuer=honor.get("issuer"),
                date=start,
                description=honor.get("description"),
            ))

    volunteer: list[VolunteerEntry] = []
    raw_vol = _get_elements(profile_obj.get("profileVolunteerExperiences")) or _included_by_type(included, "Volunteer")
    for vol in raw_vol:
        if not isinstance(vol, dict):
            continue
        org = vol.get("companyName") or (vol.get("company") or {}).get("name") or "Unknown Organization"
        start, end, _ = _parse_date_range(vol)
        volunteer.append(VolunteerEntry(
            organization=org,
            role=vol.get("role") or vol.get("title"),
            cause=vol.get("cause"),
            startDate=start,
            endDate=end,
            description=vol.get("description"),
        ))

    courses: list[str] = []
    raw_courses = _get_elements(profile_obj.get("profileCourses")) or _included_by_type(included, "Course")
    for course in raw_courses:
        if not isinstance(course, dict):
            continue
        course_name = course.get("name") or course.get("title")
        if course_name and course_name not in courses:
            courses.append(course_name)

    network_info = profile_obj.get("networkInfo") or {}
    connection_count = network_info.get("connectionsCount") or profile_obj.get("connectionsCount")
    follower_count = network_info.get("followersCount") or profile_obj.get("followersCount")

    return LinkedInProfileData(
        profileUrl=profile_url,
        publicIdentifier=public_identifier,
        name=full_name,
        headline=headline,
        location=location,
        about=about,
        profileImageUrl=profile_image_url,
        bannerImageUrl=banner_image_url,
        experience=experience,
        education=education,
        skills=skills,
        certifications=certifications,
        languages=languages,
        extras=ProfileExtras(
            recommendations=[],
            projects=projects,
            publications=publications,
            honorsAndAwards=honors,
            volunteerExperience=volunteer,
            courses=courses,
            organizations=[],
            featuredPosts=[],
            connectionCount=connection_count,
            followerCount=follower_count,
        ),
        fetchedAt=datetime.now(timezone.utc).isoformat(),
        meta=ProfileMeta(partial=len(missing_fields) > 0, missingFields=missing_fields),
    )
