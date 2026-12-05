from pipeline.validate import normalize_email, normalize_name, normalize_phone, validate


def base_record():
    return {
        "application_id": "APP-1",
        "submitted_at": "2026-11-21T10:26:00+05:30",
        "channel": "web",
        "applicant": {
            "name": "Ethan Kulkarni",
            "email": "ethan@example.org",
            "phone": "+91 70008 78237",
            "date_of_birth": "1994-03-22",
        },
        "guardian": None,
        "requested_areas": ["PRINT3D"],
        "availability": {"timezone": "Asia/Kolkata", "windows": [], "notes": ""},
        "experience": "I print things.",
        "project_idea": "A bracket.",
        "inductions": [],
        "emergency_contact": {"name": "A", "phone": "1", "relationship": "friend"},
    }


def test_good_record_is_accepted():
    assert validate(base_record()) == []


def test_missing_contact_is_rejected():
    record = base_record()
    record["applicant"]["email"] = ""
    record["applicant"]["phone"] = ""
    assert any("contact" in reason for reason in validate(record))


def test_missing_areas_is_rejected():
    record = base_record()
    record["requested_areas"] = []
    assert any("requested areas" in reason for reason in validate(record))


def test_bad_timestamp_is_rejected():
    record = base_record()
    record["submitted_at"] = "21 Nov 2026"
    assert any("submitted_at" in reason for reason in validate(record))


def test_naive_timestamp_is_rejected():
    record = base_record()
    record["submitted_at"] = "2026-11-21T10:26:00"
    assert any("submitted_at" in reason for reason in validate(record))


def test_contact_normalisation():
    assert normalize_email("  Zoya.Menon66\u200b@Example.com ") == "zoya.menon66@example.com"
    assert normalize_phone("+91 70008-45360") == "7000845360"
    assert normalize_name("  Akash   Pillai ") == "akash pillai"
