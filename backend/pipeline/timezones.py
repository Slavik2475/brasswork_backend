"""Convert applicant availability into the workshop's slot timezone.

Every conversion goes through a concrete date in the reference week so that
day-of-week and offset are handled by zoneinfo rather than by hand. A window
that crosses midnight rolls into the next day. A wall-clock time that does not
exist in the zone (the spring DST gap) is reported as unclear instead of being
silently shifted.
"""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

DAY_INDEX = {
    "mon": 0,
    "monday": 0,
    "tue": 1,
    "tues": 1,
    "tuesday": 1,
    "wed": 2,
    "weds": 2,
    "wednesday": 2,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "thursday": 3,
    "fri": 4,
    "friday": 4,
    "sat": 5,
    "saturday": 5,
    "sun": 6,
    "sunday": 6,
}


def parse_clock(value):
    """Parse 'HH:MM' (or 'H:MM') into minutes after midnight."""
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        hour, minute = int(parts[0]), int(parts[1])
    except ValueError:
        return None
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour * 60 + minute


def _day_offset(day):
    if not isinstance(day, str):
        return None
    return DAY_INDEX.get(day.strip().lower())


def _utc_interval(day, start_min, end_min, tz, week_start):
    """Absolute UTC interval for one local weekly window, or (None, reason)."""
    offset = _day_offset(day)
    if offset is None:
        return None, None, f"unrecognised day {day!r}"
    day_date = week_start + timedelta(days=offset)
    naive_start = datetime.combine(day_date, time(start_min // 60, start_min % 60))
    naive_end = naive_start + timedelta(minutes=(end_min - start_min) % (24 * 60))
    if naive_end <= naive_start:
        naive_end += timedelta(days=1)
    try:
        zone = ZoneInfo(tz)
    except ZoneInfoNotFoundError:
        return None, None, f"unknown timezone {tz!r}"
    interval = []
    for naive in (naive_start, naive_end):
        aware = naive.replace(tzinfo=zone)
        utc = aware.astimezone(timezone.utc)
        back = utc.astimezone(zone).replace(tzinfo=None)
        if back != naive:
            return None, None, f"{naive.strftime('%a %H:%M')} does not exist in {tz}"
        interval.append(utc)
    return interval[0], interval[1], None


def overlap_minutes(windows, open_slots, slot_timezone, applicant_timezone, as_of):
    """Best overlap in minutes between the applicant's week and the area's slots.

    Returns (minutes, reason). `reason` explains an unclear or failed result.
    """
    if not isinstance(applicant_timezone, str) or not applicant_timezone.strip():
        return None, "applicant has no timezone"
    if not isinstance(windows, list) or not windows:
        return None, "no availability windows given"
    if not isinstance(slot_timezone, str) or not slot_timezone.strip():
        return None, "area has no slot timezone"
    for name in (slot_timezone, applicant_timezone):
        try:
            ZoneInfo(name)
        except ZoneInfoNotFoundError:
            return None, f"unknown timezone {name!r}"

    week_start = as_of - timedelta(days=as_of.weekday())

    slot_intervals = []
    for slot in open_slots or []:
        if not isinstance(slot, (list, tuple)) or len(slot) != 3:
            return None, "open_slots entry is not [day, from, to]"
        day, start_raw, end_raw = slot
        start_min, end_min = parse_clock(start_raw), parse_clock(end_raw)
        if start_min is None or end_min is None:
            return None, f"open slot {day} {start_raw}-{end_raw} is not a valid time"
        start, end, error = _utc_interval(day, start_min, end_min, slot_timezone, week_start)
        if error:
            return None, f"open slot error: {error}"
        slot_intervals.append((start, end))

    best = 0
    problems = []
    for window in windows:
        if not isinstance(window, dict):
            problems.append("window is not an object")
            continue
        day = window.get("day")
        start_min = parse_clock(window.get("from"))
        end_min = parse_clock(window.get("to"))
        if start_min is None or end_min is None:
            problems.append(f"window {day} {window.get('from')}-{window.get('to')} is not a valid time")
            continue
        if start_min == end_min:
            problems.append(f"window {day} starts and ends at the same time")
            continue
        start, end, error = _utc_interval(
            day, start_min, end_min, applicant_timezone, week_start
        )
        if error:
            problems.append(error)
            continue
        for slot_start, slot_end in slot_intervals:
            overlap = (min(end, slot_end) - max(start, slot_start)).total_seconds() / 60
            if overlap > best:
                best = int(overlap)

    if problems:
        return None, "; ".join(problems)
    return best, ""
