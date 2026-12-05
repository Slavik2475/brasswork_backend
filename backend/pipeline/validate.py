"""Structural validation. A failure here puts the line in rejected.csv.

Only things that make the record unusable are rejections: without an id there
is nothing to refer to, without a name there is nobody to review, without one
working contact route or one requested area the application cannot proceed.
Everything that is merely suspicious (missing timezone, odd age, unknown area)
is kept and marked in the rule checks or in review reasons.
"""

import re
import unicodedata
from datetime import date, datetime

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def strip_invisible(value: str) -> str:
    """Drop zero-width and control characters used to disguise a contact."""
    return "".join(
        character
        for character in value
        if unicodedata.category(character) not in ("Cf", "Cc")
    )


def parse_dt(value):
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def parse_date(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def normalize_email(value) -> str:
    if not isinstance(value, str):
        return ""
    return strip_invisible(value).strip().lower()


def normalize_phone(value) -> str:
    if not isinstance(value, str):
        return ""
    digits = re.sub(r"\D", "", strip_invisible(value))
    if len(digits) < 7:
        return ""
    return digits[-10:]


def normalize_name(value) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(strip_invisible(value).split()).strip().lower()


def validate(record: dict) -> list[str]:
    """Return a list of rejection reasons; empty means the record is usable."""
    reasons: list[str] = []

    application_id = record.get("application_id")
    if not isinstance(application_id, str) or not application_id.strip():
        reasons.append("missing application_id")

    if parse_dt(record.get("submitted_at")) is None:
        reasons.append("submitted_at is not an ISO 8601 timestamp with an offset")

    applicant = record.get("applicant")
    if not isinstance(applicant, dict):
        reasons.append("missing applicant object")
        applicant = {}

    if not normalize_name(applicant.get("name")):
        reasons.append("missing applicant name")

    email = normalize_email(applicant.get("email"))
    phone = normalize_phone(applicant.get("phone"))
    if not email and not phone:
        reasons.append("no usable email or phone: one contact route is required")

    dob_raw = applicant.get("date_of_birth")
    if dob_raw not in (None, "") and parse_date(dob_raw) is None:
        reasons.append("date_of_birth is not a YYYY-MM-DD date")

    areas = record.get("requested_areas")
    if not isinstance(areas, list) or not areas:
        reasons.append("no requested areas")
    elif not any(isinstance(area, str) and area.strip() for area in areas):
        reasons.append("no requested areas")

    availability = record.get("availability")
    if availability is not None and not isinstance(availability, dict):
        reasons.append("availability is not an object")
    elif isinstance(availability, dict):
        windows = availability.get("windows")
        if windows is not None and not isinstance(windows, list):
            reasons.append("availability.windows is not a list")

    inductions = record.get("inductions")
    if inductions is not None and not isinstance(inductions, list):
        reasons.append("inductions is not a list")

    experience = record.get("experience")
    project = record.get("project_idea")
    for label, value in (("experience", experience), ("project_idea", project)):
        if value is not None and not isinstance(value, str):
            reasons.append(f"{label} is not text")

    return reasons
