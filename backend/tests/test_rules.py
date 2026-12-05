from datetime import date

from pipeline.rules import check_application
from pipeline.timezones import overlap_minutes

AS_OF = date(2026, 12, 1)

AREAS = {
    "as_of": "2026-12-01",
    "slot_timezone": "Asia/Kolkata",
    "areas": [
        {
            "area_id": "WOOD",
            "name": "Woodshop",
            "min_age": 16,
            "guardian_below": 18,
            "induction": "IND-WOOD",
            "open_slots": [["Tue", "18:00", "21:00"], ["Sat", "10:00", "16:00"]],
            "capacity": 8,
            "status": "open",
        },
        {
            "area_id": "ELEC",
            "name": "Electronics bench",
            "min_age": 12,
            "guardian_below": 16,
            "induction": "IND-ELEC",
            "open_slots": [["Mon", "17:00", "20:00"]],
            "capacity": 10,
            "status": "open",
        },
        {
            "area_id": "LASER",
            "name": "Laser cutter",
            "min_age": 16,
            "guardian_below": 18,
            "induction": "IND-LASER",
            "open_slots": [["Fri", "17:00", "20:00"]],
            "capacity": 4,
            "status": "closed",
            "closed_until": "2027-02-15",
            "note": "Closed for renovation.",
        },
    ],
}


def record(areas, dob="1994-03-22", windows=None, tz="Asia/Kolkata", inductions=None, guardian=None, stated_age=None):
    applicant = {"name": "Test Person", "email": "t@example.org", "phone": "7000000000", "date_of_birth": dob}
    if stated_age is not None:
        applicant["stated_age"] = stated_age
    return {
        "application_id": "APP-1",
        "submitted_at": "2026-11-21T10:26:00+05:30",
        "applicant": applicant,
        "guardian": guardian,
        "requested_areas": areas,
        "availability": {
            "timezone": tz,
            "windows": windows if windows is not None else [{"day": "Sat", "from": "10:00", "to": "12:00"}],
            "notes": "",
        },
        "experience": "",
        "project_idea": "",
        "inductions": inductions or [],
    }


def by_check(rows):
    return {(row["area_id"], row["check"]): row for row in rows}


def test_closed_area_gets_only_the_open_check():
    rows = check_application(record(["LASER"]), AREAS, AS_OF)
    assert len(rows) == 1
    assert rows[0]["check"] == "area_open"
    assert rows[0]["result"] == "fail"
    assert "2027-02-15" in rows[0]["detail"]


def test_unknown_area_is_unclear_not_closed():
    rows = check_application(record(["ROBOTICS"]), AREAS, AS_OF)
    assert len(rows) == 1
    assert rows[0]["result"] == "unclear"
    assert "ROBOTICS" in rows[0]["detail"]


def test_open_area_gets_four_checks():
    rows = check_application(record(["WOOD"]), AREAS, AS_OF)
    checks = {row["check"] for row in rows}
    assert checks == {"area_open", "age", "induction", "availability"}


def test_age_uses_date_of_birth_over_stated_age():
    rows = by_check(check_application(record(["ELEC"], dob="2011-04-07", stated_age=19), AREAS, AS_OF))
    assert rows[("ELEC", "age")]["result"] == "pass"
    assert "stated age 19" in rows[("ELEC", "age")]["detail"]


def test_below_minimum_age_fails():
    rows = by_check(check_application(record(["WOOD"], dob="2011-04-07"), AREAS, AS_OF))
    assert rows[("WOOD", "age")]["result"] == "fail"


def test_guardian_missing_is_reported_not_invented_as_a_check():
    rows = check_application(record(["WOOD"], dob="2009-06-28"), AREAS, AS_OF)
    assert all(row["check"] != "guardian" for row in rows)
    age_row = by_check(rows)[("WOOD", "age")]
    assert "no guardian details on file" in age_row["detail"]
    assert age_row["guardian_missing"] == "yes"


def test_missing_timezone_is_unclear():
    rows = by_check(check_application(record(["WOOD"], tz=None), AREAS, AS_OF))
    assert rows[("WOOD", "availability")]["result"] == "unclear"


def test_no_windows_is_unclear():
    rows = by_check(check_application(record(["WOOD"], windows=[]), AREAS, AS_OF))
    assert rows[("WOOD", "availability")]["result"] == "unclear"


def test_induction_boundaries():
    on_the_line = [{"induction": "IND-WOOD", "completed_on": "2025-12-01"}]
    too_old = [{"induction": "IND-WOOD", "completed_on": "2025-11-30"}]
    assert by_check(check_application(record(["WOOD"], inductions=on_the_line), AREAS, AS_OF))[("WOOD", "induction")]["result"] == "pass"
    assert by_check(check_application(record(["WOOD"], inductions=too_old), AREAS, AS_OF))[("WOOD", "induction")]["result"] == "fail"


def test_induction_for_another_area_does_not_count():
    rows = by_check(check_application(record(["WOOD"], inductions=[{"induction": "IND-ELEC", "completed_on": "2026-05-01"}]), AREAS, AS_OF))
    assert rows[("WOOD", "induction")]["result"] == "fail"


def test_timezone_conversion_crosses_offsets():
    # 05:00-07:00 in London on a Saturday is 10:30-12:30 in Kolkata.
    minutes, reason = overlap_minutes(
        [{"day": "Sat", "from": "05:00", "to": "07:00"}],
        [["Sat", "10:00", "16:00"]],
        "Asia/Kolkata",
        "Europe/London",
        AS_OF,
    )
    assert reason == ""
    assert minutes == 120


def test_short_overlap_fails():
    minutes, _ = overlap_minutes(
        [{"day": "Sat", "from": "10:00", "to": "10:30"}],
        [["Sat", "10:00", "16:00"]],
        "Asia/Kolkata",
        "Asia/Kolkata",
        AS_OF,
    )
    assert minutes == 30
    rows = by_check(check_application(record(["WOOD"], windows=[{"day": "Sat", "from": "10:00", "to": "10:30"}]), AREAS, AS_OF))
    assert rows[("WOOD", "availability")]["result"] == "fail"


def test_window_crossing_midnight_does_not_crash():
    minutes, reason = overlap_minutes(
        [{"day": "Fri", "from": "22:00", "to": "02:00"}],
        [["Fri", "17:00", "20:00"]],
        "Asia/Kolkata",
        "Asia/Kolkata",
        AS_OF,
    )
    assert reason == ""
    assert minutes == 0


def test_unknown_timezone_is_reported():
    minutes, reason = overlap_minutes(
        [{"day": "Sat", "from": "10:00", "to": "12:00"}],
        [["Sat", "10:00", "16:00"]],
        "Asia/Kolkata",
        "Mars/Olympus",
        AS_OF,
    )
    assert minutes is None
    assert "Mars/Olympus" in reason


def test_unknown_day_is_reported():
    minutes, reason = overlap_minutes(
        [{"day": "Funday", "from": "10:00", "to": "12:00"}],
        [["Sat", "10:00", "16:00"]],
        "Asia/Kolkata",
        "Asia/Kolkata",
        AS_OF,
    )
    assert minutes is None
    assert "Funday" in reason
