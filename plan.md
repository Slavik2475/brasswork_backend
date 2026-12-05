> **Layout note:** the review page now lives in its own repository, `brasswork_frontend`; everything under `backend/` here is the pipeline and API.

# Plan — Brasswork Makerspace application triage (CMTPL take-home)

Deadline: **Mon 7 Dec 2026, 23:59 IST**. The deliverable is a public GitHub repo whose README, DESIGN, AI_LOG, CHANGELOG, `output/` and screen recording satisfy the task, and that survives being run on **unseen data in the same format**.

Governing rule for every design decision: **the model drafts, a person decides.** No code path may accept, reject or book an applicant, and the review app must always show the draft as a draft, separate from the staff decision.

---

## 1. Data facts (verified by inspecting `data/`)

Run on the shipped files, adjudicating at `as_of = 2026-12-01` (from `areas.json`):

- 210 lines in `applications.jsonl`: **209 parse, 1 malformed** (line 156, `APP-40318`, truncated/invalid JSON → `rejected.csv`).
- **Duplicate `application_id` `APP-41327`** appears twice, byte-identical → keep one, never emit it twice.
- Real re-applications identified by contact details: duplicate email `akash.pillai38@example.org`, shared family email `kulkarni.family@example.net`, duplicate phone `7000059432`, duplicate names (Akash Pillai, Zoya Menon). These need the "latest submission replaces earlier" rule.
- **Unknown area `ROBOTICS`** (`APP-33641` alongside `ELEC`) → unknown, not "closed".
- **Missing timezone** (`null`) on 2 applications; one also has **no availability windows** but notes "weekday evenings".
- **No contact details** (`APP-99744`, email and phone both empty) → reject (required: one way to contact).
- **No requested areas** (`APP-99745`) → reject (required: ≥1 area).
- **Stated age vs DOB mismatch** (`APP-45073`: stated 19, DOB 2011-04-07 → 15) → DOB wins, mismatch is a review reason.
- 3 applications have a guardian object; `guardian_below` differs per area (16 / 18).
- `LASER` is **closed** until 2027-02-15; `METAL` has `min_age` 18; inductions exist for all areas except LASER.
- Channels: 181 web, 28 paper; timezones: Asia/Kolkata, Asia/Singapore, Europe/London, Asia/Dubai.
- `labelled_sample.jsonl`: 30 rows, tags from the 8 allowed labels, 4 rows `needs_review = true` (S27 empty text, S28 health/accessibility request, S29 prompt-injection text, S30 Spanish).

## 2. Stack and repository layout

Python 3.11+ for pipeline, eval and review app (single language, `zoneinfo` in stdlib for IANA zones, SQLite for decision history, FastAPI + uvicorn to serve a small vanilla-JS front end). Dependencies pinned in `requirements.txt` (`fastapi`, `uvicorn`, `httpx`, `python-dotenv`, `pytest`). No key, no model SDK — the LLM is plain HTTP to an OpenAI-compatible `/chat/completions`.

```
brasswork/
  pipeline/            run.py (CLI), loader.py, validate.py, supersede.py,
                       rules.py, timezones.py, draft.py, offline_draft.py,
                       llm.py, schemas.py, writers.py
  app/                 server.py, db.py, static/ (index.html, app.js, style.css)
  eval/                evaluate.py  (writes output/eval.md)
  data/                untouched input files
  output/              committed run artefacts (real model run)
  tests/               test_validate.py, test_supersede.py, test_rules.py, test_offline_draft.py
  README.md DESIGN.md AI_LOG.md CHANGELOG.md plan.md
  .env.example .gitignore requirements.txt
```

CLI shape required by the brief:

```
python -m pipeline.run --input data --output output [--offline]
```

App start: `python -m app.server` (one command, opens on `127.0.0.1:8000`, reads `output/`).

## 3. Pipeline stages

1. **Load + validate** (`loader.py`, `validate.py`): read line by line, `json.loads` inside try/except so one bad line never stops the run. Validation per the dictionary: required `application_id`, applicant `name`, ≥1 of `email`/`phone`, ≥1 `requested_areas`; shape/type checks on `submitted_at` (ISO 8601 with offset), `date_of_birth`, `availability.windows`, `inductions`. Any failure → `rejected.csv` row `line_number, application_id, reason` (line_number counts from 1, application_id empty when unparseable). Never mutate input files.
2. **Person identity + supersession** (`supersede.py`): person key = normalised email; else normalised phone digits (last 10); else normalised name. Within a person, order by `submitted_at` (tie-break: later line number). All but the latest → `superseded.csv` (`application_id, replaced_by`). Exact duplicate lines (same id, same content) collapse silently; same `application_id` with *different* content is a data conflict: keep latest, log the older as superseded with a note in `review_reasons`.
3. **Rule checks** (`rules.py`, `timezones.py`) — **code only, never the model**, one row per requested area per check:
   - `area_open`: `pass` when `status == "open"`; `fail` when `closed` (detail includes `closed_until` + note); `unclear` for unknown area ids. Closed/unknown areas get **only** this row.
   - `age`: DOB-derived age at `as_of` vs `min_age` (pass/fail). Detail states the computed age; if `stated_age` disagrees with DOB, detail says so (DOB is authoritative). If age passes but applicant is below `guardian_below`, result stays `pass` and detail records guardian on file / missing — guardian is reported, not invented into a fifth check.
   - `induction`: valid iff an induction with `induction == area.induction` and `completed_on` within 12 months before `as_of`; `pass` = valid induction on record, `fail` = none/expired (detail gives date and expiry), `unclear` = malformed date.
   - `availability`: convert each applicant window to `slot_timezone` (`zoneinfo`), match day against `open_slots`, sum overlap; `pass` if any overlap ≥ 60 min (detail shows best overlap), `fail` if windows exist but none reach 60 min, `unclear` if timezone missing/unrecognised or no windows (detail quotes `notes`).
   - Boundary care: windows that cross midnight, unknown day names, `from >= to`, DST ambiguity; all produce `unclear` with a reason rather than a crash.
4. **Drafting** (`draft.py`, `llm.py` / `offline_draft.py`): exactly one `drafts.jsonl` object per current application, schema-validated before writing. Shared post-processing for both modes:
   - `tags` filtered to the 8 allowed labels;
   - `evidence[].quote` must be a **verbatim substring** of the named field, else dropped (code enforces this; the model cannot fabricate quotes);
   - `needs_review` / `review_reasons` = model flags **OR** deterministic flags (age below guardian threshold, no/expired induction, availability gap, unknown area, closed area, DOB/age mismatch, empty free-text, injection-like text);
   - `drafted_by` = `llm` | `offline`, `model` = model name or `""`.
   LLM mode: strict JSON output, `response_format={"type":"json_object"}` where supported with a plain-JSON fallback, one retry on invalid JSON then a deterministic offline draft for that record (marked `drafted_by: offline`, reason logged), 30 s timeout, bounded concurrency (4), prompt-injection hardening (free text is quoted data, never instructions), no PII beyond what the reviewer needs. Offline mode: deterministic keyword/lexicon classifier + templated note; **zero network calls**, no key required, all four files still written.
5. **Writers** (`writers.py`): CSV via `csv` module with newline handling and stable column order; `drafts.jsonl` with `ensure_ascii=False`; output dir created if missing; atomic-ish writes (temp file + replace) so a crash cannot leave half a CSV.

## 4. Review web app

- FastAPI + SQLite (`app/data/review.db`, git-ignored). Tables: `decisions(application_id, decision, reason, decided_by, decided_at)` and `decision_history(id, application_id, decision, reason, changed_at, changed_by, note)` — every change appends history; the app **never edits `drafts.jsonl`**.
- REST: list with filters (search, needs_review, decision state, area, rule fail), detail (application + `rule_checks.csv` rows + draft, draft labelled "Draft for a person to review — not a decision"), `POST /api/decisions` (validates decision ∈ {book_induction, request_info, decline}; decline requires a reason), `GET /api/history/{id}`, `GET /export/decisions.csv` streaming all decisions (one row per application with current decision + reason + timestamp).
- UI: single page, list + detail pane, explicit "Draft" badge, rule results colour-coded, decision form with reason, history timeline, export button. Read-only on the draft. Keyboard-usable, no framework build step.

## 5. Evaluation (`eval/evaluate.py` → `output/eval.md`)

Runs the same drafting path on `labelled_sample.jsonl` (mode via `--offline`/env; report both if a model is available) and writes **only computed numbers**:
- tag micro/macro precision, recall, F1 and exact-set match against `expected_tags`;
- `needs_review` accuracy, precision, recall, confusion counts, and a per-case table of misses (S27–S30 are the expected hard cases);
- stability: 3 repeat runs at temperature 0.2 (offline: identical by construction — say so), report field-level change rate / mean Jaccard on tags;
- latency: p50/p90/max per draft (wall clock in the script).
Records the command, model name, timestamp and counts in the file header so the numbers are reproducible.

## 6. Workflow (as the brief grades process)

1. `git init`; `.gitignore` for `.env`, `app/data/`, `__pycache__`, `.venv`, screen recordings > size limit; **never** edit `data/`.
2. Branch per feature (`feat/loader`, `feat/supersession`, `feat/rules`, `feat/timezones`, `feat/drafting-offline`, `feat/llm-drafting`, `feat/review-app`, `feat/eval`, `docs/*`), commit in small steps, merge via pull requests (GitHub; `gh pr create` if available, otherwise open PRs in the browser and merge with a merge commit — PR numbers recorded in CHANGELOG).
3. **Tag `v0.1`** once `--offline` produces `rejected.csv`, `superseded.csv`, `rule_checks.csv`, `drafts.jsonl` end to end on the shipped data.
4. **Tag `v1.0`** after app, eval, docs, real model run in `output/`.
5. `CHANGELOG.md` (Keep-a-Changelog style) updated per merge; `AI_LOG.md` maintained **as we go** with real entries: what AI did, at least three concrete cases where it was wrong or its output was changed, and how it was caught (e.g. a mis-keyed timezone overlap, a fabricated evidence quote, an over-eager tag).

## 7. Docs and demo

- `README.md`: what it is, requirements, install, run pipeline (offline + model), env vars, start app, how to run eval, model used (name/params/quant), runtime version, hardware, draft latency, and the recording link. Every command tested from a clean venv.
- `DESIGN.md` (≤2 pages): architecture, rules in code vs model, exactly what is sent to the model and why (fields, redaction, no rule verdicts sent as truth, evidence quoting), what is left to a person, what is not handled (capacity/pricing/scheduling, guardian verification, multi-language free text, timezone edge cases, no auto-decisions).
- `.env.example` with `LLM_BASE_URL=`, `LLM_MODEL=`, `LLM_API_KEY=` and no values.
- `output/` committed from a real model run; `eval.md` alongside.
- 3-minute screen recording of the app in use (recorded by the user; the repo README links it, or the file is committed under a size limit).

## 8. Milestones

| # | Milestone | Done when |
|---|---|---|
| M1 | Scaffold + git + branch/PR flow | repo initialised, first PR merged, CHANGELOG started |
| M2 | Loader + validation | 1 malformed line, 2 bad-contact/area rows land in `rejected.csv` with reasons; run continues |
| M3 | Supersession | duplicate id + email/phone/name reapplications resolve to latest; `superseded.csv` correct |
| M4 | Rules + timezones | 4 checks per open area, 1 for closed/unknown; LASER closed, ROBOTICS unclear, APP-45073 age 15 fail/guardian note |
| M5 | Offline drafting | deterministic drafts for all current apps, schemas valid → **tag v0.1** |
| M6 | LLM drafting | env-var config, JSON validation, quote verification, retry/fallback, injection-safe prompts |
| M7 | Review app | list/filter/detail, draft labelled, decisions + history, CSV export |
| M8 | Eval | `output/eval.md` fully generated, includes run-to-run and latency |
| M9 | Tests + docs + real run | pytest green; README/DESIGN/AI_LOG/CHANGELOG final; `output/` from a model run → **tag v1.0** |
| M10 | Demo + submission | 3-min recording, public repo link, access check (invite `Sekiro825` only if private) |

## 9. Verification (each milestone, and before tagging v1.0)

- `pytest -q` (validator, supersession, rules incl. timezone overlap and 12-month induction boundary, offline draft schema).
- Offline run on `data/`: assert header/columns of all CSVs, one `drafts.jsonl` line per current application, no network from `--offline` (no key set, assert it succeeds), no writes outside `output/`.
- Second fixture folder with different-but-valid data (mirroring "another set of files in the same format") to prove no hard-coded ids.
- App: start, load fixtures, filter, open a record, save each decision type, change a decision and see history, export CSV and validate columns.
- Eval script rerun; numbers in README/DESIGN copied **from** `eval.md`.
- Clean-clone test: fresh venv, follow README verbatim, run pipeline offline and start app; `git checkout v0.1` and run it.

## 10. Risks / open items

- No model key available yet → develop against offline drafts and a mock OpenAI-compatible server; real-model run and the "compare hosted vs local" numbers need one provider (local Ollama bonus optional, depends on hardware).
- Screen recording must be made by the user on this machine (I cannot record their desktop); the plan keeps the repo complete without it and lists it as a submission step.
- Privacy: drafts and app show applicant PII only locally; `.env` never committed; `LLM_API_KEY` read from env only.
