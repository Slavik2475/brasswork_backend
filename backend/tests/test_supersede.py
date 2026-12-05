from pipeline.supersede import Record, resolve


def make(application_id, name, email, phone, submitted_at, experience="x"):
    return Record(
        1,
        {
            "application_id": application_id,
            "submitted_at": submitted_at,
            "applicant": {"name": name, "email": email, "phone": phone},
            "experience": experience,
        },
    )


def test_latest_submission_wins():
    older = make("APP-1", "Zoya Menon", "zoya@example.com", "7000000001", "2026-11-05T10:00:00+05:30")
    newer = make("APP-2", "Zoya Menon", "zoya@example.com", "", "2026-11-20T10:00:00+05:30")
    current, superseded, notes = resolve([older, newer])
    assert [record.application_id for record in current] == ["APP-2"]
    assert superseded == [{"application_id": "APP-1", "replaced_by": "APP-2"}]
    assert notes["APP-2"]


def test_invisible_characters_do_not_hide_a_reapplication():
    older = make("APP-1", "Zoya Menon", "zoya.menon66@example.com", "", "2026-11-05T10:00:00+05:30")
    newer = make("APP-2", "Zoya Menon", "zoya.menon66\u200b@example.com", "", "2026-11-20T10:00:00+05:30")
    current, superseded, _ = resolve([older, newer])
    assert [record.application_id for record in current] == ["APP-2"]
    assert superseded[0]["application_id"] == "APP-1"


def test_shared_family_email_keeps_different_people():
    kiran = make("APP-1", "Kiran Kulkarni", "family@example.net", "7000000001", "2026-11-13T10:00:00+05:30")
    divya = make("APP-2", "Divya Kulkarni", "family@example.net", "7000000002", "2026-11-21T10:00:00+05:30")
    current, superseded, _ = resolve([kiran, divya])
    assert sorted(record.application_id for record in current) == ["APP-1", "APP-2"]
    assert superseded == []


def test_identical_duplicate_line_is_dropped_silently():
    first = make("APP-1", "Akash Pillai", "akash@example.org", "7000059432", "2026-11-14T10:00:00+05:30")
    second = make("APP-1", "Akash Pillai", "akash@example.org", "7000059432", "2026-11-14T10:00:00+05:30")
    current, superseded, _ = resolve([first, second])
    assert len(current) == 1
    assert superseded == []


def test_same_id_different_content_keeps_latest_and_is_noted():
    older = make("APP-1", "Akash Pillai", "akash@example.org", "", "2026-11-10T10:00:00+05:30", "first")
    newer = make("APP-1", "Akash Pillai", "akash@example.org", "", "2026-11-14T10:00:00+05:30", "second")
    current, superseded, notes = resolve([older, newer])
    assert len(current) == 1
    assert current[0].data["experience"] == "second"
    assert superseded == [{"application_id": "APP-1", "replaced_by": "APP-1"}]
    assert any("different content" in note for note in notes["APP-1"])


def test_different_people_with_same_first_name_are_kept():
    one = make("APP-1", "Akash Pillai", "a1@example.org", "", "2026-11-10T10:00:00+05:30")
    two = make("APP-2", "Akash Pillai", "a2@example.org", "", "2026-11-12T10:00:00+05:30")
    current, superseded, _ = resolve([one, two])
    assert len(current) == 2
    assert superseded == []
