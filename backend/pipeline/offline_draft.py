"""Deterministic drafter used by --offline and as the fallback for the model.

It is a lexicon and a set of clause rules, deliberately simple and inspectable:
no network, no key, same output every time. It drafts; it never decides.
"""

import re

from .schemas import ALLOWED_TAGS

TAG_KEYWORDS = {
    "woodworking": [
        "carpentry", "carpenter", "woodwork", "woodworking", "wooden", "wood",
        "shelves", "shelf", "bookshelf", "workbench", "furniture", "chisel",
        "dovetail", "timber", "plywood", "joiner", "sanding", "hand tools",
    ],
    "electronics": [
        "solder", "soldering", "arduino", "raspberry", "circuit", "circuits",
        "led", "leds", "pcb", "resistor", "capacitor", "wiring", "breadboard",
        "electronic", "electronics", "microcontroller", "radio", "radios",
        "oscilloscope", "esp32",
    ],
    "3d_printing": [
        "3d printing", "3d printer", "3d printers", "3d print", "3d", "printer",
        "printers", "printing", "filament", "slicer", "cad", "stl", "pla",
        "petg", "keyring", "keyrings",
    ],
    "laser_cutting": ["laser", "engrave", "engraving", "acrylic", "cut file"],
    "textiles": [
        "sew", "sewing", "stitch", "stitching", "embroidery", "embroider",
        "knit", "knitting", "crochet", "fabric", "textile", "textiles", "quilt",
        "jacket", "loom", "pattern cutting", "dressmaking", "hemming",
    ],
    "metalwork": [
        "weld", "welding", "mig", "tig", "steel", "metal", "forge", "forging",
        "fabrication", "aluminium", "aluminum", "grill", "anvil", "brazing",
        "sheet metal",
    ],
    "software": [
        "python", "code", "coding", "programmer", "programming", "software",
        "script", "scripts", "algorithm", "api", "automation", "javascript",
        "home-automation", "home automation",
    ],
    "repair": [
        "repair", "repairs", "fix", "fixing", "fixed", "broken", "salvage",
        "diagnose", "malfunction", "faulty",
    ],
}

# A few Spanish cues so a non-English application is not tagged as nothing.
EXTRA_KEYWORDS = {
    "repair": ["reparar", "arreglar", "averiado", "roto"],
    "electronics": ["soldar", "circuito", "radio"],
    "woodworking": ["madera", "carpinteria"],
    "textiles": ["coser", "tela", "tejer"],
    "metalwork": ["soldadura", "metal"],
    "3d_printing": ["impresora", "imprimir"],
}

# Activities that belong to one specific area. A clause that names one of these
# is about that craft, so the generic "repair" label is not added on top.
ACTIVITY_KEYWORDS = {
    "woodworking": {"carpentry", "woodwork", "woodworking", "sanding", "chisel"},
    "electronics": {"solder", "soldering", "arduino", "wiring", "breadboard", "radio", "radios"},
    "3d_printing": {"printing", "printer", "filament", "slicer", "cad"},
    "laser_cutting": {"laser", "engrave", "engraving"},
    "textiles": {"sew", "sewing", "knit", "knitting", "crochet", "stitch"},
    "metalwork": {"weld", "welding", "forge", "forging", "brazing"},
    "software": {"code", "coding", "programming", "script"},
}

NEGATIONS = (
    "don't", "do not", "doesn't", "didn't", "not interested", "no interest",
    "rather not", "not keen", "avoid", "never", "not really", "isn't",
)

RESTRICTIONS = ("only want to", "just want to", "here i only", "only here to")

CLAUSE_SPLIT = re.compile(r"[.;!?,]+")


def _clauses(text: str) -> list[str]:
    if not isinstance(text, str):
        return []
    if not text.strip():
        return []
    return [part for part in CLAUSE_SPLIT.split(text) if part and part.strip()]


def _has_word(clause: str, word: str) -> bool:
    return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", clause) is not None


def _matches(clause: str) -> list[tuple[str, str]]:
    """Return (tag, matched keyword) pairs for one clause."""
    lowered = clause.lower()
    found: list[tuple[str, str]] = []
    for tag in ALLOWED_TAGS:
        for keyword in TAG_KEYWORDS[tag] + EXTRA_KEYWORDS.get(tag, []):
            if _has_word(lowered, keyword):
                found.append((tag, keyword))
                break
    return found


def _negated(clause: str) -> bool:
    lowered = clause.lower()
    return any(negation in lowered for negation in NEGATIONS)


def _activity_tags(found: list[tuple[str, str]]) -> set[str]:
    tags = set()
    for tag, keyword in found:
        if keyword in ACTIVITY_KEYWORDS.get(tag, set()):
            tags.add(tag)
    return tags


def classify(texts) -> tuple[list[str], list[dict]]:
    """Return (tags, evidence candidates) for a set of (field, text) pairs."""
    collected: dict[str, str] = {}
    evidence: list[dict] = []
    restriction: list[str] | None = None

    for field, text in texts:
        for clause in _clauses(text):
            found = _matches(clause)
            if not found:
                continue

            if _negated(clause):
                # "I don't want to do woodwork" must not tag woodworking.
                found = []
            if not found:
                continue

            activities = _activity_tags(found)
            if activities:
                found = [pair for pair in found if not (pair[0] == "repair" and activities)]

            lowered = clause.lower()
            if any(marker in lowered for marker in RESTRICTIONS):
                restriction = [tag for tag, _ in found]

            for tag, _keyword in found:
                collected.setdefault(tag, clause.strip())
                if not any(item["field"] == field and item["quote"] == clause.strip() for item in evidence):
                    evidence.append({"field": field, "quote": clause.strip()})

    if restriction is not None:
        collected = {tag: quote for tag, quote in collected.items() if tag in restriction}

    tags = [tag for tag in ALLOWED_TAGS if tag in collected]
    evidence = [item for item in evidence if item["field"] and item["quote"]]
    return tags, evidence


AREA_TAGS = {
    "woodworking": "WOOD",
    "electronics": "ELEC",
    "3d_printing": "PRINT3D",
    "laser_cutting": "LASER",
    "textiles": "TEXT",
    "metalwork": "METAL",
}


def draft(experience: str, project_idea: str, requested_areas=None, area_names=None) -> dict:
    """Produce the raw draft object for one applicant's free text."""
    texts = [("experience", experience or ""), ("project_idea", project_idea or "")]
    tags, evidence = classify(texts)

    requested_areas = [area for area in (requested_areas or []) if area]
    area_names = area_names or {}
    wanted = {AREA_TAGS[tag]: tag for tag in tags if tag in AREA_TAGS}

    suggested = []
    for area_id in requested_areas:
        tag = wanted.get(area_id)
        if tag:
            reason = f"the applicant's own text points at {tag.replace('_', ' ')}"
        else:
            reason = "requested by the applicant; nothing in the text supports or rules it out"
        suggested.append({"area_id": area_id, "reason": reason})

    areas_text = ", ".join(
        f"{area_id} ({area_names.get(area_id, area_id)})" for area_id in requested_areas
    ) or "no area"
    if tags:
        summary = (
            f"Applicant asks for {areas_text}. Their own words point to "
            f"{', '.join(tags)}. Draft for a person to review."
        )
    else:
        summary = (
            f"Applicant asks for {areas_text}, but the free text does not clearly "
            "match any of the makerspace's listed activities. Draft for a person to review."
        )

    questions = []
    if not (experience or "").strip():
        questions.append("Ask what they have made or worked on before.")
    if not (project_idea or "").strip():
        questions.append("Ask what they want to build or learn first.")
    if not tags:
        questions.append("Confirm which activity they actually want to use.")
    if not requested_areas:
        questions.append("Confirm which area they are applying for.")

    review_reasons = []
    if not (experience or "").strip() and not (project_idea or "").strip():
        review_reasons.append("the applicant left both free-text answers empty")

    return {
        "tags": tags,
        "summary": summary,
        "suggested_areas": suggested,
        "evidence": evidence,
        "questions_for_staff": questions,
        "needs_review": bool(review_reasons),
        "review_reasons": review_reasons,
    }
