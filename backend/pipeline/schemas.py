"""Shared constants for the Brasswork triage pipeline."""

ALLOWED_TAGS = [
    "woodworking",
    "electronics",
    "3d_printing",
    "laser_cutting",
    "textiles",
    "metalwork",
    "software",
    "repair",
]

# What a member of staff may record. The pipeline never sets these.
DECISIONS = ("book_induction", "request_info", "decline")

DECISION_LABELS = {
    "book_induction": "Book induction",
    "request_info": "Ask for more info",
    "decline": "Decline",
}

DRAFT_FIELDS = (
    "application_id",
    "tags",
    "summary",
    "suggested_areas",
    "evidence",
    "questions_for_staff",
    "needs_review",
    "review_reasons",
    "drafted_by",
    "model",
)

EVIDENCE_FIELDS = ("experience", "project_idea", "availability.notes", "project_idea")


def clean_tags(values):
    """Keep only labels the makerspace actually uses, in canonical order."""
    if not isinstance(values, (list, tuple)):
        return []
    seen = set()
    for value in values:
        if not isinstance(value, str):
            continue
        tag = value.strip().lower().replace(" ", "_").replace("-", "_")
        if tag in ALLOWED_TAGS:
            seen.add(tag)
    return [tag for tag in ALLOWED_TAGS if tag in seen]
