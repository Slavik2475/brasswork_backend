"""Rule checks. Pure code, no model, one row per area per check.

The checks answer four questions for each area the applicant asked for:
is the area open, are they old enough, do they hold a current induction, and
can they actually get to a session. Anything the data cannot answer is
`unclear` with a reason, never a guess.
"""

from datetime import date, timedelta

from .timezones import overlap_minutes

YEAR_DAYS = 365


def _as_of(value) -> date:
    return value if isinstance(value, date) else date.fromisoformat(str(value))


def _parse_date(value):
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def age_at(dob, as_of: date):
    if dob is None:
        return None
    years = as_of.year - dob.year
    if (as_of.month, as_of.day) < (dob.month, dob.day):
        years -= 1
    return years


def _row(application_id, area_id, check, result, detail):
    return {
        "application_id": application_id,
        "area_id": area_id,
        "check": check,
        "result": result,
        "detail": detail,
    }


def check_application(record: dict, areas: dict, as_of: date) -> list[dict]:
    application_id = record.get("application_id", "")
    area_lookup = {area["area_id"]: area for area in areas.get("areas", [])}
    slot_timezone = areas.get("slot_timezone", "Asia/Kolkata")
    rows: list[dict] = []

    applicant = record.get("applicant") or {}
    dob = _parse_date(applicant.get("date_of_birth"))
    stated_age = applicant.get("stated_age")
    applicant_age = age_at(dob, as_of)

    availability = record.get("availability") or {}
    availability_tz = availability.get("timezone")
    windows = availability.get("windows") or []
    availability_notes = (availability.get("notes") or "").strip()

    requested = []
    for area_id in record.get("requested_areas") or []:
        if isinstance(area_id, str) and area_id.strip() and area_id not in requested:
            requested.append(area_id.strip())

    for area_id in requested:
        area = area_lookup.get(area_id)
        if area is None:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "area_open",
                    "unclear",
                    f"area {area_id!r} is not in areas.json, so its slots and age limits are unknown",
                )
            )
            continue

        status = area.get("status", "open")
        if status == "open":
            rows.append(_row(application_id, area_id, "area_open", "pass", "area is open"))
        else:
            detail = f"area status is {status!r}"
            if area.get("closed_until"):
                detail += f"; closed until {area['closed_until']}"
            if area.get("note"):
                detail += f" ({area['note']})"
            rows.append(_row(application_id, area_id, "area_open", "fail", detail))
            continue

        # age
        min_age = area.get("min_age")
        guardian_below = area.get("guardian_below")
        if applicant_age is None:
            rows.append(
                _row(application_id, area_id, "age", "unclear", "no usable date of birth")
            )
        else:
            detail = f"age {applicant_age} on {as_of.isoformat()}, minimum {min_age}"
            if dob is not None:
                detail += f" (date of birth {dob.isoformat()})"
            if isinstance(stated_age, int) and stated_age != applicant_age:
                detail += (
                    f"; stated age {stated_age} does not match the date of birth,"
                    " the date of birth was used"
                )
            guardian_missing = False
            if isinstance(guardian_below, int) and applicant_age < guardian_below:
                if record.get("guardian"):
                    detail += f"; under {guardian_below}, guardian details on file"
                else:
                    guardian_missing = True
                    detail += f"; under {guardian_below}, no guardian details on file"
            result = "pass" if isinstance(min_age, int) and applicant_age >= min_age else "fail"
            row = _row(application_id, area_id, "age", result, detail)
            if guardian_missing:
                row["guardian_missing"] = "yes"
            rows.append(row)

        # induction
        needed = area.get("induction")
        inductions = record.get("inductions") or []
        cutoff = as_of - timedelta(days=YEAR_DAYS)
        best = None
        malformed = []
        for entry in inductions:
            if not isinstance(entry, dict):
                malformed.append("entry is not an object")
                continue
            if needed and entry.get("induction") != needed:
                continue
            completed = _parse_date(entry.get("completed_on"))
            if completed is None:
                malformed.append(f"unreadable completion date {entry.get('completed_on')!r}")
                continue
            if best is None or completed > best:
                best = completed
        if needed and not inductions:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "induction",
                    "fail",
                    f"no induction on record; {needed} needed",
                )
            )
        elif best is None and malformed:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "induction",
                    "unclear",
                    "; ".join(malformed),
                )
            )
        elif best is None:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "induction",
                    "fail",
                    f"no induction for this area; {needed} needed",
                )
            )
        elif best < cutoff:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "induction",
                    "fail",
                    f"{needed} completed {best.isoformat()}, older than 12 months"
                    f" (valid until {cutoff.isoformat()})",
                )
            )
        else:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "induction",
                    "pass",
                    f"{needed} completed {best.isoformat()}",
                )
            )

        # availability
        minutes, reason = overlap_minutes(
            windows,
            area.get("open_slots"),
            slot_timezone,
            availability_tz,
            as_of,
        )
        if minutes is None:
            detail = reason or "availability could not be read"
            if availability_notes:
                detail += f"; applicant notes: {availability_notes!r}"
            rows.append(_row(application_id, area_id, "availability", "unclear", detail))
        elif minutes >= 60:
            rows.append(
                _row(
                    application_id,
                    area_id,
                    "availability",
                    "pass",
                    f"best overlap {minutes} min with the area's open slots",
                )
            )
        else:
            detail = f"best overlap {minutes} min; at least 60 min is needed"
            if availability_notes:
                detail += f"; applicant notes: {availability_notes!r}"
            rows.append(_row(application_id, area_id, "availability", "fail", detail))

    return rows


def check_all(records, areas: dict, as_of: date) -> list[dict]:
    rows: list[dict] = []
    for record in records:
        rows.extend(check_application(record.data, areas, as_of))
    rows.sort(key=lambda row: (row["application_id"], row["area_id"], row["check"]))
    return rows
