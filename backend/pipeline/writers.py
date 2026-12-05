"""Write the four output files.

Each file is written to a temporary sibling and moved into place, so a crash
mid-run cannot leave a half-written CSV that looks complete.
"""

import csv
import json
import os
import tempfile
from pathlib import Path

REJECTED_COLUMNS = ["line_number", "application_id", "reason"]
SUPERSEDED_COLUMNS = ["application_id", "replaced_by"]
RULE_COLUMNS = ["application_id", "area_id", "check", "result", "detail"]


def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_path = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.replace(temp_path, path)
    except BaseException:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise


def write_csv(path: Path, columns, rows) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_path = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({column: row.get(column, "") for column in columns})
        os.replace(temp_path, path)
    except BaseException:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
        raise


def write_jsonl(path: Path, rows) -> None:
    lines = [json.dumps(row, ensure_ascii=False, sort_keys=False) for row in rows]
    _atomic_write_text(Path(path), "\n".join(lines) + ("\n" if lines else ""))


def write_all(output_dir, rejected, superseded, rule_rows, drafts) -> None:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    write_csv(output_dir / "rejected.csv", REJECTED_COLUMNS, rejected)
    write_csv(output_dir / "superseded.csv", SUPERSEDED_COLUMNS, superseded)
    write_csv(output_dir / "rule_checks.csv", RULE_COLUMNS, rule_rows)
    write_jsonl(output_dir / "drafts.jsonl", drafts)
