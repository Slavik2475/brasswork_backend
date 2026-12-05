"""Read the applications file one line at a time.

A single unreadable line must never stop the run: every line is parsed on its
own and a failure is reported with the line number it came from.
"""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass
class SourceLine:
    line_number: int
    data: dict | None
    error: str | None


def load_lines(path: Path) -> list[SourceLine]:
    """Return every non-blank line with its 1-based line number."""
    path = Path(path)
    lines: list[SourceLine] = []
    with path.open("r", encoding="utf-8-sig") as handle:
        for line_number, raw in enumerate(handle, start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                lines.append(SourceLine(line_number, None, _short_error(exc)))
                continue
            if not isinstance(data, dict):
                lines.append(
                    SourceLine(line_number, None, "line is not a JSON object")
                )
                continue
            lines.append(SourceLine(line_number, data, None))
    return lines


def _short_error(exc: json.JSONDecodeError) -> str:
    return f"malformed JSON: {exc.msg} (line {exc.lineno} column {exc.colno})"


def load_jsonl(path: Path) -> list[dict]:
    """Lenient reader used for the labelled sample."""
    rows: list[dict] = []
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        for raw in handle:
            raw = raw.strip()
            if not raw:
                continue
            try:
                row = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows
