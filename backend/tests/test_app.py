import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.server import create_app

APPLICATION = {
    "application_id": "APP-1",
    "submitted_at": "2026-11-21T10:26:00+05:30",
    "channel": "web",
    "applicant": {
        "name": "Test Person",
        "email": "t@example.org",
        "phone": "7000000000",
        "date_of_birth": "1994-03-22",
    },
    "guardian": None,
    "requested_areas": ["WOOD"],
    "availability": {"timezone": "Asia/Kolkata", "windows": [], "notes": ""},
    "experience": "I build shelves.",
    "project_idea": "A workbench.",
    "inductions": [],
    "emergency_contact": {"name": "A", "phone": "1", "relationship": "friend"},
}

DRAFT = {
    "application_id": "APP-1",
    "tags": ["woodworking"],
    "summary": "Applicant asks for WOOD.",
    "suggested_areas": [{"area_id": "WOOD", "reason": "requested"}],
    "evidence": [{"field": "experience", "quote": "I build shelves."}],
    "questions_for_staff": [],
    "needs_review": True,
    "review_reasons": ["availability could not be checked"],
    "drafted_by": "offline",
    "model": "",
}


def build_client(tmp_path: Path) -> TestClient:
    input_dir = tmp_path / "data"
    output_dir = tmp_path / "output"
    input_dir.mkdir()
    output_dir.mkdir()
    (input_dir / "applications.jsonl").write_text(
        json.dumps(APPLICATION) + "\n", encoding="utf-8"
    )
    (output_dir / "drafts.jsonl").write_text(json.dumps(DRAFT) + "\n", encoding="utf-8")
    (output_dir / "rule_checks.csv").write_text(
        "application_id,area_id,check,result,detail\n"
        "APP-1,WOOD,availability,unclear,no windows\n",
        encoding="utf-8",
    )
    app = create_app(output_dir, input_dir, tmp_path / "review.db")
    return TestClient(app)


def test_list_detail_and_summary_work_off_the_main_thread(tmp_path):
    client = build_client(tmp_path)
    summary = client.get("/api/summary")
    assert summary.status_code == 200
    assert summary.json()["applications"] == 1

    listing = client.get("/api/applications")
    assert listing.status_code == 200
    assert listing.json()["applications"][0]["application_id"] == "APP-1"

    detail = client.get("/api/applications/APP-1")
    assert detail.status_code == 200
    body = detail.json()
    assert body["draft"]["drafted_by"] == "offline"
    assert body["rule_checks"][0]["result"] == "unclear"
    assert body["decision"] is None


def test_unknown_application_is_404(tmp_path):
    client = build_client(tmp_path)
    assert client.get("/api/applications/APP-404").status_code == 404


def test_decline_needs_a_reason(tmp_path):
    client = build_client(tmp_path)
    response = client.post(
        "/api/decisions",
        json={"application_id": "APP-1", "decision": "decline", "reason": "  "},
    )
    assert response.status_code == 422


def test_unknown_decision_is_rejected(tmp_path):
    client = build_client(tmp_path)
    response = client.post(
        "/api/decisions",
        json={"application_id": "APP-1", "decision": "approve", "reason": "looks fine"},
    )
    assert response.status_code == 422


def test_decision_is_stored_with_history_and_exported(tmp_path):
    client = build_client(tmp_path)
    first = client.post(
        "/api/decisions",
        json={
            "application_id": "APP-1",
            "decision": "request_info",
            "reason": "Ask which evenings suit.",
            "decided_by": "Sam",
        },
    )
    assert first.status_code == 200

    second = client.post(
        "/api/decisions",
        json={
            "application_id": "APP-1",
            "decision": "book_induction",
            "reason": "Evenings confirmed.",
            "decided_by": "Sam",
        },
    )
    assert second.status_code == 200
    history = second.json()["history"]
    assert [entry["decision"] for entry in history] == ["request_info", "book_induction"]

    export = client.get("/export/decisions.csv")
    assert export.status_code == 200
    lines = export.text.strip().splitlines()
    assert lines[0] == "application_id,decision,reason,decided_by,decided_at"
    assert "book_induction" in lines[1]


def test_filters(tmp_path):
    client = build_client(tmp_path)
    assert client.get("/api/applications?review=yes").json()["count"] == 1
    assert client.get("/api/applications?review=no").json()["count"] == 0
    assert client.get("/api/applications?area=WOOD").json()["count"] == 1
    assert client.get("/api/applications?area=METAL").json()["count"] == 0
    assert client.get("/api/applications?decision=none").json()["count"] == 1
    assert client.get("/api/applications?q=shelves").json()["count"] == 1
    assert client.get("/api/applications?q=nothing").json()["count"] == 0
