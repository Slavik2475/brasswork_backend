# Brasswork Makerspace — backend

Pipeline and API for makerspace application triage. The pipeline turns a folder
of applications into rejects, superseded applications, per-area rule checks and
one drafted review per application; the API serves those drafts and records what
staff decide.

**The model drafts. A person decides.** Nothing here accepts, rejects, books or
ranks an applicant.

The review page is a separate repository (`brasswork_frontend`) that calls this
API from the browser.

```
backend/
  pipeline/   run.py (CLI), loader, validate, supersede, rules, timezones, draft, llm, writers
  api/        server.py (JSON API), db.py (SQLite decisions)
  eval/       evaluate.py → output/eval.md
  tests/      pytest suite
  data/       the supplied files, unmodified
  output/     rejected.csv, superseded.csv, rule_checks.csv, drafts.jsonl, eval.md
var/          runtime state (decisions database), git-ignored
```

## Requirements

Python 3.11+ (built on 3.14.7).

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

`tzdata` is in `requirements.txt` on purpose: Windows does not ship the IANA
timezone database `zoneinfo` needs, and without it every availability check
becomes `unclear`.

## Run the pipeline

```bash
cd backend

# no model, no key, no network
python -m pipeline.run --input data --output output --offline

# with an OpenAI-compatible chat completions endpoint
python -m pipeline.run --input data --output output
```

The second form reads `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` from the
environment or from a `.env` next to this file (`.env` is git-ignored; real
environment variables win). `LLM_BASE_URL` is the base of an OpenAI-compatible
API — `/chat/completions` is appended unless present.

Groq works as-is:

```
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_MODEL=openai/gpt-oss-120b     # or openai/gpt-oss-20b for speed
LLM_API_KEY=gsk_...               # from console.groq.com/keys
```

Groq retired the older `llama-3.3-70b-versatile` and `llama-3.1-8b-instant` ids
for Free and Developer plans on 16 August 2026, so use a current id from
`console.groq.com/docs/models`.

Output, always all four files:

| File | One row per | Columns |
| --- | --- | --- |
| `rejected.csv` | line that could not be used | `line_number, application_id, reason` |
| `superseded.csv` | earlier application replaced by a later one | `application_id, replaced_by` |
| `rule_checks.csv` | requested area × check | `application_id, area_id, check, result, detail` |
| `drafts.jsonl` | current application | `application_id, tags, summary, suggested_areas, evidence, questions_for_staff, needs_review, review_reasons, drafted_by, model` |

`result` is `pass`, `fail` or `unclear`; `unclear` is used wherever the data
cannot answer the question, with the reason in `detail`.

On the supplied data, offline:

```
205 current applications, 3 rejected, 1 superseded, 962 rule checks
(182 fail, 3 unclear), 205 drafts (13 need review, 205 offline)
```

Two runs on the same input are byte-identical.

## Run the API

```bash
cd backend
python -m api.server                    # http://127.0.0.1:8000
python -m api.server --port 8000 --output output --input data --db var/review.db
```

CORS is enabled for the local review-page origins (`127.0.0.1:5500` and
`localhost:5500`); add others with `--allow-origin http://host:port`.

| Endpoint | Purpose |
| --- | --- |
| `GET /api/health` | liveness and loaded application count |
| `GET /api/summary` | totals and decisions by type |
| `GET /api/applications?q=&review=&decision=&area=&rule=&limit=` | filterable list |
| `GET /api/applications/{id}` | application, rule checks, draft, decision, history |
| `POST /api/decisions` | `{application_id, decision, reason, decided_by}` |
| `GET /export/decisions.csv` | current decision per application |

Decisions are `book_induction`, `request_info` or `decline`; declining requires
a reason. Every save appends to `decision_history`. The draft is never edited and
never exported as a decision.

## Deploy on Render

The project runs as two Render services: this repository (the API) and
`brasswork_frontend` (the static review page). `render.yaml` in each repository
defines them; the manual equivalent is:

| Setting | Value |
| --- | --- |
| Type | Web Service, runtime Python 3 |
| Root Directory | `backend` |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn api.asgi:app --host 0.0.0.0 --port $PORT` |
| Health Check Path | `/api/health` |

Environment variables beyond the model settings:

| Key | Example value | Purpose |
| --- | --- | --- |
| `PYTHON_VERSION` | `3.12.7` | pin the runtime |
| `ALLOWED_ORIGINS` | `https://brasswork-frontend.onrender.com` | CORS origins for the review page, comma-separated |
| `DB_PATH` | `var/review.db` or `/var/data/review.db` | decisions database |
| `OUTPUT_DIR` | `output` | pipeline output (default) |
| `INPUT_DIR` | `data` | supplied applications (default) |
| `LLM_BASE_URL` | `https://api.groq.com/openai/v1` | model endpoint |
| `LLM_MODEL` | `openai/gpt-oss-120b` | model id |
| `LLM_API_KEY` | `gsk_...` | set in the dashboard only, never in git |

Two things to know about the free instance type:

- **The disk is ephemeral.** Decisions recorded in the app are lost on every
  deploy or restart. For a real review session, use a paid instance and add a
  disk mounted at `/var/data`, then set `DB_PATH=/var/data/review.db`.
- **It sleeps** after 15 minutes idle, so the first request after a pause takes
  roughly 30 seconds.

The service has no authentication: `output/` and the review page contain
applicant data, so keep the URL to yourself.

## Evaluation

```bash
cd backend
python -m eval.evaluate --offline      # the deterministic drafter
python -m eval.evaluate                # the model in LLM_*
```

Writes `output/eval.md` with computed numbers only: tag precision/recall/F1 and
exact-set match, needs-review precision/recall and agreement, the cases it got
wrong, tag-set Jaccard across three repeated runs, and per-draft latency.

Measured offline on `data/labelled_sample.jsonl` (30 rows):

| Measure | Value |
| --- | --- |
| Exact tag-set match | 0.967 (29/30) |
| Micro precision / recall / F1 | 0.955 / 1.000 / 0.988 |
| Needs-review agreement | 1.000 |
| p50 latency per draft | 0.001 s |

The single tag error is `S30`, Spanish text whose `repair` tag is dropped; that
row is flagged for review anyway.

## Tests

```bash
cd backend
python -m pytest -q      # 43 tests
```

## What the data contained

- line 156 is truncated JSON (`APP-40318`) → rejected, run continues
- `APP-41327` appears twice, byte-identical → collapsed
- Zoya Menon applied twice, the second time with a zero-width space in the email
  → normalised, latest kept, earlier superseded (`APP-76366`)
- `kulkarni.family@example.net` is used by two different applicants → not merged
- `ROBOTICS` is not an area → `unclear`, not "closed"
- `LASER` closed until 2027-02-15 → one `fail` row, no further checks
- two applications have `timezone: null` → availability `unclear`, notes quoted
- `APP-45073` states age 19, date of birth makes them 15 → DOB wins, flagged
- `APP-99744` has no contact details, `APP-99745` no requested areas → rejected

## Limits

- Capacity, pricing and scheduling are not modelled.
- Guardian consent is recorded, not verified.
- Non-English free text is flagged, not translated.
- The API has no authentication: it is a local review tool.
- `output/` here is an offline run — set `LLM_*` and re-run to produce model drafts.

Design reasoning: `DESIGN.md`. Where AI was used and where it was wrong: `AI_LOG.md`.
