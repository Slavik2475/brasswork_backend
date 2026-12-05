# Changelog

All notable changes to this project. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed
- Split the project into two repositories: `brasswork_backend` (pipeline and
  API) and `brasswork_frontend` (the review page). The API now sends CORS
  headers for the review page's origin, and `output/` is captured under
  `backend/`.

### Added
- `DESIGN.md`, `AI_LOG.md`, evaluation report in `output/eval.md`.

## [v1.0] — 2026-12-04

### Added
- Review web app: filterable list, application detail, rule checks, draft shown
  as a draft, staff decision with required reason to decline, decision history,
  `decisions.csv` export.
- Evaluation script (`python -m eval.evaluate`) writing `output/eval.md` with
  computed tag and needs-review metrics, wrong cases, run-to-run stability and
  per-draft latency.
- Tests for validation, supersession, rule checks and drafting.

## [v0.1] — 2026-12-04

First end-to-end offline run: `python -m pipeline.run --input data --output output --offline`
writes all four files and needs no key.

### Added
- CLI pipeline with `--input`, `--output`, `--offline`.
- Line-by-line loader: one malformed line is rejected, the run continues.
- Validation with reasons: missing id, no contact route, no requested areas,
  bad timestamp.
- Supersession by name plus shared contact, latest submission wins, exact
  duplicates collapsed, same id with different content noted.
- Rule checks in code: `area_open`, `age`, `induction`, `availability` with
  `zoneinfo` conversion into the workshop's timezone and a 60-minute overlap
  rule; `unclear` instead of a guess.
- Deterministic offline drafter: eight allowed tags, clause-level negation,
  verbatim evidence only, deterministic review flags.
- OpenAI-compatible drafting path (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`)
  with JSON validation, one retry, per-application offline fallback, and code-side
  filtering of tags and evidence quotes.

### Fixed
- Windows has no IANA timezone database out of the box; added `tzdata` so
  availability checks work on the target machine.
- A zero-width space in an email address hid a genuine re-application; contact
  details are now normalised before comparison.
- Supersession keyed on email alone would have merged two people sharing a family
  inbox; it now also requires the same name.
- Review flags fired on the normal state of having no induction yet, flagging
  every application; only states a person must resolve are flagged now.
