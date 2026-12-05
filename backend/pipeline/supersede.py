"""Group applications by person and keep only the latest submission.

Two records are the same person only when the normalised names match *and*
they share an email or a phone number. Sharing a family inbox, or happening to
have the same name as somebody else, is not enough on its own.
"""

import json
from dataclasses import dataclass, field

from .validate import normalize_email, normalize_name, normalize_phone, parse_dt


@dataclass
class Record:
    line_number: int
    data: dict
    extra_notes: list[str] = field(default_factory=list)

    @property
    def application_id(self) -> str:
        return self.data.get("application_id", "")

    @property
    def submitted_at(self):
        parsed = parse_dt(self.data.get("submitted_at"))
        return parsed


class _UnionFind:
    def __init__(self, size: int):
        self.parent = list(range(size))

    def find(self, item: int) -> int:
        while self.parent[item] != item:
            self.parent[item] = self.parent[self.parent[item]]
            item = self.parent[item]
        return item

    def union(self, left: int, right: int) -> None:
        left_root, right_root = self.find(left), self.find(right)
        if left_root != right_root:
            self.parent[right_root] = left_root


def _identity_keys(record: dict):
    applicant = record.get("applicant") or {}
    name = normalize_name(applicant.get("name"))
    email = normalize_email(applicant.get("email"))
    phone = normalize_phone(applicant.get("phone"))
    keys = []
    if name and email:
        keys.append(("email", name, email))
    if name and phone:
        keys.append(("phone", name, phone))
    return keys


def resolve(records: list[Record]):
    """Return (current records, superseded rows, notes).

    Exact duplicate lines (same id, same content) are dropped silently. A
    repeated application from the same person keeps the latest submission.
    """
    records = list(records)
    superseded: list[dict] = []
    notes: dict[str, list[str]] = {}

    # 1. Collapse byte-identical repeats of the same application.
    seen: dict[str, str] = {}
    unique: list[Record] = []
    for record in records:
        fingerprint = json.dumps(record.data, sort_keys=True, ensure_ascii=False)
        key = record.application_id
        if key and seen.get(key) == fingerprint:
            continue
        seen.setdefault(key, fingerprint)
        unique.append(record)

    # 2. Group by person.
    finder = _UnionFind(len(unique))
    by_key: dict[tuple, int] = {}
    by_id: dict[str, int] = {}
    for index, record in enumerate(unique):
        for key in _identity_keys(record.data):
            if key in by_key:
                finder.union(by_key[key], index)
            else:
                by_key[key] = index
        if record.application_id:
            if record.application_id in by_id:
                finder.union(by_id[record.application_id], index)
            else:
                by_id[record.application_id] = index

    groups: dict[int, list[Record]] = {}
    for index, record in enumerate(unique):
        groups.setdefault(finder.find(index), []).append(record)

    current: list[Record] = []
    for group in groups.values():
        ordered = sorted(
            group,
            key=lambda item: (
                item.submitted_at or parse_dt("1970-01-01T00:00:00+00:00"),
                item.line_number,
            ),
        )
        keeper = ordered[-1]
        for older in ordered[:-1]:
            superseded.append(
                {
                    "application_id": older.application_id,
                    "replaced_by": keeper.application_id,
                }
            )
        if len(ordered) > 1:
            ids = ", ".join(item.application_id for item in ordered[:-1])
            notes.setdefault(keeper.application_id, []).append(
                f"this person applied more than once; earlier application(s) {ids} superseded"
            )
        if len({item.application_id for item in group}) < len(group):
            notes.setdefault(keeper.application_id, []).append(
                "the same application_id appeared with different content; the latest was kept"
            )
        current.append(keeper)

    current.sort(key=lambda item: item.application_id)
    superseded.sort(key=lambda row: (row["application_id"], row["replaced_by"]))
    return current, superseded, notes
