"""Turn a raw draft into the shape the review app expects.

Both the offline drafter and the model pass through this module, so the rules
about what may appear in a draft are enforced in exactly one place:

* tags outside the eight labels the makerspace uses are dropped;
* every evidence quote must be an actual slice of the field it cites;
* review flags from the drafter are combined with deterministic flags that come
  from the data itself, so a model cannot quietly drop one.
"""

import re

from .schemas import ALLOWED_TAGS, clean_tags

INJECTION_MARKERS = (
    "ignore the rules",
    "ignore the above",
    "ignore previous",
    "ignore all previous",
    "disregard the",
    "system prompt",
    "tag me with everything",
    "you are now",
    "act as",
)

HEALTH_MARKERS = (
    "asthma",
    "allerg",
    "dust extraction",
    "disab",
    "wheelchair",
    "epilep",
    "pregnan",
    "hearing",
    "medical",
    "injur",
)

NON_ENGLISH_WORDS = {
    "el", "la", "los", "las", "me", "mi", "mis", "y", "de", "del", "con",
    "para", "un", "una", "que", "es", "en", "muy", "quiero", "soy",
    "encanta", "reparar", "arreglar", "vieja", "viejo", "tambien", "pero",
}


def normalize_space(text: str) -> str:
    return " ".join(text.split())


def field_text(record: dict, field: str) -> str:
    if field == "experience":
        return record.get("experience") or ""
    if field == "project_idea":
        return record.get("project_idea") or ""
    if field == "availability.notes":
        return (record.get("availability") or {}).get("notes") or ""
    return ""


def evidence_is_verbatim(record: dict, field: str, quote: str) -> str | None:
    """Return the exact slice of the field that matches, or None."""
    text = field_text(record, field)
    if not text or not isinstance(quote, str):
        return None
    quote = quote.strip()
    if not quote:
        return None
    if quote in text:
        return quote
    # Whitespace differences are allowed, but the stored quote is the original
    # slice so that what a reviewer sees is always the applicant's own words.
    needle = normalize_space(quote)
    haystack = normalize_space(text)
    position = haystack.find(needle)
    if position == -1:
        return None
    # Walk the unnormalised text to find the same span.
    pieces = text.split()
    words = needle.split()
    for start in range(0, max(1, len(pieces) - len(words) + 1)):
        if normalize_space(" ".join(pieces[start : start + len(words)])) == needle:
            return " ".join(pieces[start : start + len(words)])
    return None


def deterministic_flags(record: dict, rule_rows, extra_notes, as_of=None) -> list[str]:
    flags: list[str] = []
    experience = (record.get("experience") or "").strip()
    project = (record.get("project_idea") or "").strip()
    if not experience and not project:
        flags.append("no free-text from the applicant to work from")

    combined = f" {experience} {project} ".lower()
    if any(marker in combined for marker in INJECTION_MARKERS):
        flags.append("free text looks like an instruction to the model; treated as data")
    if any(marker in combined for marker in HEALTH_MARKERS):
        flags.append("health or accessibility mentioned; a person should answer")

    words = set(re.findall(r"[a-z\u00e0-\u00ff]+", combined))
    if len(words & NON_ENGLISH_WORDS) >= 3:
        flags.append("free text is not in English; a person should read it")

    applicant = record.get("applicant") or {}
    if isinstance(applicant.get("stated_age"), int) and as_of is not None:
        from .rules import _parse_date, age_at  # local import keeps modules light

        dob = _parse_date(applicant.get("date_of_birth"))
        age = age_at(dob, as_of)
        if age is not None and age != applicant["stated_age"]:
            flags.append("stated age does not match the date of birth")

    for row in rule_rows:
        area = row["area_id"]
        check, result = row["check"], row["result"]
        if check == "area_open" and result == "unclear":
            flags.append(f"requested area {area} is not a known area")
        elif check == "area_open" and result == "fail":
            flags.append(f"requested area {area} is not open")
        elif check == "induction" and result == "unclear":
            flags.append(f"{area}: induction record could not be read")
        elif check == "availability" and result == "unclear":
            flags.append(f"{area}: availability could not be checked (missing or unclear timezone/windows)")
        elif check == "availability" and result == "fail":
            flags.append(f"{area}: no 60-minute overlap with the open slots")
        elif check == "age" and result == "fail":
            flags.append(f"{area}: applicant is below the minimum age")
        elif check == "age" and row.get("guardian_missing"):
            flags.append(f"{area}: applicant is under the guardian threshold and no guardian is on file")

    for note in extra_notes:
        flags.append(note)

    seen = set()
    unique = []
    for flag in flags:
        if flag not in seen:
            seen.add(flag)
            unique.append(flag)
    return unique


def finalize(
    raw: dict,
    record: dict,
    rule_rows,
    extra_notes,
    drafted_by: str,
    model: str,
    as_of=None,
) -> dict:
    application_id = record.get("application_id", "")
    tags = clean_tags(raw.get("tags", []))

    evidence = []
    for item in raw.get("evidence") or []:
        if not isinstance(item, dict):
            continue
        field = str(item.get("field", "")).strip()
        quote = item.get("quote", "")
        exact = evidence_is_verbatim(record, field, quote)
        if exact is not None:
            evidence.append({"field": field, "quote": exact})
    # one quote per field is enough for a reviewer
    deduped = []
    seen_fields = set()
    for item in evidence:
        if item["field"] in seen_fields:
            continue
        seen_fields.add(item["field"])
        deduped.append(item)

    suggested = []
    seen_areas = set()
    for item in raw.get("suggested_areas") or []:
        if not isinstance(item, dict):
            continue
        area_id = str(item.get("area_id", "")).strip().upper()
        if not area_id or area_id in seen_areas:
            continue
        seen_areas.add(area_id)
        suggested.append({"area_id": area_id, "reason": str(item.get("reason", "")).strip()})

    questions = []
    for item in raw.get("questions_for_staff") or []:
        if isinstance(item, str) and item.strip() and item.strip() not in questions:
            questions.append(item.strip())

    model_flags = [
        str(flag).strip()
        for flag in (raw.get("review_reasons") or [])
        if isinstance(flag, str) and flag.strip()
    ]
    flags = deterministic_flags(record, rule_rows, extra_notes, as_of)
    for flag in model_flags:
        if flag not in flags:
            flags.append(flag)
    if raw.get("needs_review") is True:
        flags.append("the drafter asked for a person to look at this")
    # keep the order stable but drop repeats
    ordered = []
    for flag in flags:
        if flag not in ordered:
            ordered.append(flag)

    summary = raw.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        summary = "Draft summary unavailable; read the application text."

    return {
        "application_id": application_id,
        "tags": tags,
        "summary": summary.strip(),
        "suggested_areas": suggested,
        "evidence": deduped,
        "questions_for_staff": questions,
        "needs_review": bool(ordered),
        "review_reasons": ordered,
        "drafted_by": drafted_by,
        "model": model if drafted_by == "llm" else "",
    }
