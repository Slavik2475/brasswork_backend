# AI log

Where AI — a coding assistant plus a drafting model — was used, and where it was
wrong. Kept as the work happened; the failures are the useful part.

## How AI was used

- Reading the brief and data dictionary, profiling `applications.jsonl`, and
  drafting `plan.md`.
- Writing the pipeline, the review app, the evaluation script and the tests.
- Drafting review text for each application (the `llm` path in
  `pipeline/draft.py`), with a deterministic offline drafter as the fallback.

Every rule check, every validation decision and every accept/decline is code or
a person. AI produced text and code; it made no decisions about applicants.

## Times AI was wrong

### 1. It ignored that Windows ships without a timezone database

The first version of `pipeline/timezones.py` used `zoneinfo` and nothing else.
On this machine every conversion raised `ZoneInfoNotFoundError`, so all 241
availability checks came back `unclear — unknown timezone 'Asia/Kolkata'`
— including obviously valid applications. The pipeline still "worked": it wrote
all four files and exited 0.

Caught by reading the row counts instead of the exit status: 241 of 241
availability checks unclear is not a plausible result for a dataset where most
applicants gave a timezone. Fixed by depending on `tzdata`, which is what makes
`zoneinfo` portable, and by adding a test that asserts a real overlap in
minutes rather than just "no exception".

### 2. It missed a re-application hidden by an invisible character

The plan said to key supersession on the email address. The first
implementation compared emails exactly, so Zoya Menon appeared twice: once as
`zoya.menon66@example.com` and once as `zoya.menon66@example.com` with a
zero-width space before the `@`. Same person, two applications, and the pipeline
kept both.

Caught by printing every duplicate group by email, phone and name while
validating the loader, rather than trusting that "no duplicates found" meant
there were none. Fixed by stripping Unicode format and control characters
before normalising contact details (`pipeline/validate.py::strip_invisible`), and
covered by a test.

The same check showed the plan's rule was wrong in the other direction: keying on
email alone would have merged two different people who share
`kulkarni.family@example.net`. Supersession now requires a matching name *and* a
matching contact detail.

### 3. It flagged almost everything for review

The first version ORed every non-passing rule check into `needs_review`, so 205
of 205 drafts were flagged. The largest contributor was `induction: fail` — 178
applications — which is the normal state of a new applicant: people apply in
order to *get* an induction. A flag that is always on tells a reviewer nothing.

Caught by counting review reasons across all drafts instead of looking at one.
Fixed by flagging only states a person must actually resolve: closed or unknown
area, below the minimum age, under the guardian threshold with no guardian,
availability that cannot be established or does not overlap, an age that
contradicts the date of birth, unreadable induction records, empty free text,
non-English text, suspected instructions in the text. Result: 12 of 205 flagged,
every one of them worth a look.

### 4. It tagged "repair" on top of the craft the applicant named

The offline drafter tagged `S12` (`"I repair old radios as a hobby. I worked in
a fabrication shop years ago."`) as `electronics, metalwork, repair`, one tag
too many. Generic "repair" was being added even when the sentence names the
specific craft.

Caught by running the evaluation and reading the wrong-cases table, which is why
that table exists. Fixed with a clause rule: when a clause names a craft
activity, the generic `repair` label is not added for the same clause. That
took exact tag-set agreement on the labelled sample from 0.933 to 0.967.

### 5. It trusted a model-shaped output while developing

`pipeline/draft.py::finalize` was originally written assuming the model returns
every field. A response missing `evidence`, or with `evidence` as a string
instead of a list, crashed the run. Nothing about the model contract guarantees
shape.

Caught by feeding the finalizer deliberately broken drafts in the tests
(a fabricated quote, unknown tags, missing keys). Fixed by validating every
field on the way in and defaulting to something a reviewer can read.

## What this means for the deliverable

The failures above were all caught by looking at aggregates and at the data, not
by reading the code back. The pipeline is deliberately loud in three places so
the next failure is visible too: `unclear` instead of a guess, counts printed at
the end of every run, and an evaluation that names the cases it got wrong.
