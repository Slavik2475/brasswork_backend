"""Review API: applications, rule checks, drafts and staff decisions.

    cd backend && python -m api.server

This process serves JSON only. The review page lives in its own repository
(`brasswork_frontend`) and calls this API from the browser, which is why CORS
is configured here. Only the decisions database is written; the pipeline output
and the supplied data are read-only.
"""

import argparse
import csv
import io
import json
from pathlib import Path
from typing import Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import db
from pipeline.schemas import DECISIONS

DEFAULT_ORIGINS = [
    "http://127.0.0.1:5500",
    "http://localhost:5500",
    "http://127.0.0.1:3000",
    "http://localhost:3000",
]


class DecisionIn(BaseModel):
    application_id: str = Field(min_length=1)
    decision: str
    reason: str = ""
    decided_by: str = "staff"


def load_applications(input_dir: Path) -> dict:
    applications = {}
    path = Path(input_dir) / "applications.jsonl"
    if not path.exists():
        return applications
    with path.open("r", encoding="utf-8-sig") as handle:
        for raw in handle:
            raw = raw.strip()
            if not raw:
                continue
            try:
                record = json.loads(raw)
            except json.JSONDecodeError:
                continue
            application_id = record.get("application_id")
            if not application_id:
                continue
            existing = applications.get(application_id)
            # keep the most recently submitted version of a repeated id
            if existing is None or (
                str(record.get("submitted_at", "")) >= str(existing.get("submitted_at", ""))
            ):
                applications[application_id] = record
    return applications


def load_jsonl(path: Path) -> list[dict]:
    rows = []
    path = Path(path)
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8-sig") as handle:
        for raw in handle:
            raw = raw.strip()
            if not raw:
                continue
            try:
                rows.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
    return rows


def load_rule_rows(path: Path) -> dict:
    grouped: dict[str, list[dict]] = {}
    path = Path(path)
    if not path.exists():
        return grouped
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            grouped.setdefault(row["application_id"], []).append(row)
    return grouped


def create_app(
    output_dir: Path,
    input_dir: Path,
    db_path: Path,
    allow_origins: Optional[list[str]] = None,
) -> FastAPI:
    applications = load_applications(input_dir)
    drafts = {row["application_id"]: row for row in load_jsonl(Path(output_dir) / "drafts.jsonl")}
    rules = load_rule_rows(Path(output_dir) / "rule_checks.csv")
    connection = db.connect(db_path)

    app = FastAPI(title="Brasswork application review API")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(allow_origins or DEFAULT_ORIGINS),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type"],
    )
    app.state.connection = connection
    app.state.applications = applications
    app.state.drafts = drafts
    app.state.rules = rules

    @app.get("/api/health")
    def health():
        return {"status": "ok", "applications": len(drafts)}

    @app.get("/api/applications")
    def list_applications(
        q: str = "",
        review: Optional[str] = None,
        decision: Optional[str] = None,
        area: Optional[str] = None,
        rule: Optional[str] = None,
        limit: int = Query(default=500, ge=1, le=2000),
    ):
        decided = {row["application_id"]: row for row in db.all_decisions(connection)}
        needle = q.strip().lower()
        results = []
        for application_id, draft in drafts.items():
            application = applications.get(application_id, {})
            applicant = application.get("applicant") or {}
            areas = [area_id for area_id in application.get("requested_areas") or []]

            if needle:
                haystack = " ".join(
                    str(part)
                    for part in (
                        application_id,
                        applicant.get("name", ""),
                        applicant.get("email", ""),
                        applicant.get("phone", ""),
                        application.get("experience", ""),
                        application.get("project_idea", ""),
                    )
                ).lower()
                if needle not in haystack:
                    continue

            if review == "yes" and not draft.get("needs_review"):
                continue
            if review == "no" and draft.get("needs_review"):
                continue

            current = decided.get(application_id)
            current_decision = current["decision"] if current else None
            if decision == "none" and current_decision:
                continue
            if decision and decision != "none" and current_decision != decision:
                continue

            if area and area not in areas:
                continue

            if rule:
                rows = rules.get(application_id, [])
                if rule == "fail" and not any(row["result"] == "fail" for row in rows):
                    continue
                if rule == "unclear" and not any(row["result"] == "unclear" for row in rows):
                    continue

            results.append(
                {
                    "application_id": application_id,
                    "name": applicant.get("name", ""),
                    "areas": areas,
                    "needs_review": bool(draft.get("needs_review")),
                    "tags": draft.get("tags", []),
                    "decision": current_decision,
                    "decided_at": current["decided_at"] if current else None,
                    "decided_by": current["decided_by"] if current else None,
                    "submitted_at": application.get("submitted_at", ""),
                }
            )

        results.sort(key=lambda item: item["application_id"])
        return {"count": len(results), "applications": results[:limit]}

    @app.get("/api/applications/{application_id}")
    def get_application(application_id: str):
        draft = drafts.get(application_id)
        if draft is None:
            raise HTTPException(status_code=404, detail="no draft for that application")
        return {
            "application": applications.get(application_id),
            "draft": draft,
            "rule_checks": rules.get(application_id, []),
            "decision": db.get_decision(connection, application_id),
            "history": db.history(connection, application_id),
        }

    @app.post("/api/decisions")
    def post_decision(payload: DecisionIn):
        if payload.application_id not in drafts:
            raise HTTPException(status_code=404, detail="no draft for that application")
        if payload.decision not in DECISIONS:
            raise HTTPException(status_code=422, detail="unknown decision")
        reason = payload.reason.strip()
        if payload.decision == "decline" and not reason:
            raise HTTPException(status_code=422, detail="a reason is required to decline")
        saved = db.save_decision(
            connection,
            payload.application_id,
            payload.decision,
            reason,
            payload.decided_by,
        )
        return {
            "decision": saved,
            "history": db.history(connection, payload.application_id),
        }

    @app.get("/export/decisions.csv")
    def export_decisions():
        rows = db.all_decisions(connection)
        buffer = io.StringIO()
        fieldnames = ["application_id", "decision", "reason", "decided_by", "decided_at"]
        writer = csv.DictWriter(buffer, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        return Response(
            content=buffer.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="decisions.csv"'},
        )

    @app.get("/api/summary")
    def summary():
        decided = db.all_decisions(connection)
        counts: dict[str, int] = {}
        for row in decided:
            counts[row["decision"]] = counts.get(row["decision"], 0) + 1
        return {
            "applications": len(drafts),
            "needs_review": sum(1 for draft in drafts.values() if draft.get("needs_review")),
            "decided": len(decided),
            "by_decision": counts,
        }

    return app


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="python -m api.server")
    parser.add_argument("--output", default="output", help="folder with the pipeline output")
    parser.add_argument("--input", default="data", help="folder with applications.jsonl")
    parser.add_argument("--db", default="var/review.db", help="path for the decisions database")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument(
        "--allow-origin",
        action="append",
        default=None,
        help="origin allowed to call this API (repeatable); defaults to the local review-page origins",
    )
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    app = create_app(
        Path(args.output),
        Path(args.input),
        Path(args.db),
        allow_origins=args.allow_origin,
    )
    print(f"review API on http://{args.host}:{args.port}  (drafts from {Path(args.output).resolve()})")
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


application = None


if __name__ == "__main__":
    raise SystemExit(main())
