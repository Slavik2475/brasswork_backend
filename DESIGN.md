# Design

## What this is

A triage pipeline and a review app for makerspace applications. The pipeline
turns one JSONL file of applications into a list of rejects, a list of
superseded applications, per-area rule checks and one drafted review per
application. The app shows a person those drafts next to the rule results and
records what that person decides.

The single constraint everything else follows from: **the model drafts, a
person decides.** No code path accepts, rejects, books or ranks an applicant,
and the app never writes to the draft.

## Shape

```
data/applications.jsonl ─┐
data/areas.json ─────────┴─> loader ─> validate ─> supersede ─> rules ──┐
                                                       │                │
                                                       └──> drafting <─┘
                                                                 │
                       rejected.csv  superseded.csv  rule_checks.csv  drafts.jsonl
                                                                 │
                                                        review app (SQLite for decisions)
```

`python -m pipeline.run --input data --output output [--offline]` is the whole
pipeline. It has no database, no server and no state between runs: same input,
same output, byte for byte. `backend/api/server.py` is a separate process that only
reads `output/`.

## What the code decides, and what it only reports

The four rule checks are pure code, run against `areas.json`:

| Check | Question | How it is answered |
| --- | --- | --- |
| `area_open` | is this area taking people? | `status` in `areas.json`; closed and unknown areas stop here |
| `age` | is the applicant old enough? | age at `as_of` from `date_of_birth`, never `stated_age` |
| `induction` | is there a current induction? | same induction id, `completed_on` within 12 months of `as_of` |
| `availability` | can they reach a session? | applicant windows converted to `Asia/Kolkata` and intersected with `open_slots`; 60 minutes required |

Three results, not two: `pass`, `fail`, `unclear`. `unclear` exists so the code
never has to guess. A missing timezone, an unknown day name, a malformed date
or an area id nobody has heard of all become `unclear` with the reason written
into the detail column, which is what a person needs to see.

Closed and unknown areas get exactly one row (`area_open`) instead of four,
because age and availability for an area that is not taking people would only
add noise.

The applicant's `stated_age` is never used for the decision. When it disagrees
with the date of birth, the code says so in the detail and adds a review reason.
Guardianship is reported inside the `age` detail rather than invented as a fifth
check: `guardian_below` differs per area (16 for the electronics bench, 18 for
the woodshop), and a missing guardian is a "look at this" flag, not a rejection.

## What the model does, and what it is given

The model produces a draft: tags from a closed list of eight, a short summary,
suggested areas, evidence quotes, questions for staff, and a review flag with
reasons. It is given the applicant's free text, requested areas, availability,
induction ids held, the list of area ids and names, an age band — and nothing
that would let it decide. Rule verdicts are deliberately **not** sent as truth:
if the model were told "age: fail", it would start reasoning about the outcome
instead of summarising the application. The rule results reach the reviewer
through `rule_checks.csv`, and the deterministic flags are merged in after
drafting, so the model cannot suppress one.

Free text is quoted as data in the prompt, and the system prompt says so. The
output is JSON; a response is rejected if it is not JSON, retried once, and then
replaced by a deterministic offline draft marked `drafted_by: offline` with a
review reason saying why. A failed model never fails the run.

Two things are enforced in code after the model answers, because a language
model will not reliably enforce them itself:

- **Tags** are filtered against the eight allowed labels.
- **Evidence quotes** must be a substring of the field they cite. A quote that
  is not in the application is dropped, so a fabricated quotation cannot reach a
  reviewer. When the model's quote differs only in whitespace, the exact slice
  of the applicant's text is stored instead, so what is shown is always their
  own words.

`drafts.jsonl` carries `drafted_by` and `model`, so every draft says where it
came from.

## Supersession

People reapply. Records are grouped only when the normalised names match *and*
they share an email or phone number, because the same family can use one inbox
(`kulkarni.family@example.net` is used by two different applicants in the
sample data). The latest `submitted_at` survives, ties go to the later line.
Identical duplicate lines collapse silently; the same `application_id` with
different content keeps the latest version and is noted for review. Contact
details are normalised before comparison — including invisible characters, which
is how one genuine re-application was hiding in plain sight.

## Review app

FastAPI, one static page, SQLite for decisions only. The detail view separates
three things visually and in the data model: the application as submitted, the
rule checks, and the draft (marked *Draft — not a decision*). The decision form
is a separate card; each save appends a row to `decision_history`, so a changed
mind leaves a trail. `decisions.csv` exports the current decision per
application, never the draft.

Declining requires a reason; booking an induction or asking for more information
does not, but the field is there for all three.

## Not handled

- Capacity, pricing and session scheduling. `capacity` is in `areas.json` and is
  untouched by this system; it is a human problem.
- Guardian verification: the code records whether a guardian is on file, not
  whether that guardian consented.
- Free text in languages other than English: it is flagged for a person, not
  translated.
- Timezone edge cases beyond honest reporting: DST gaps become `unclear`; an
  ambiguous hour inside a DST fall-back is resolved to the first occurrence.
- Anything that would be a decision. There is no scoring, no ranking, no
  auto-approval, and the export contains only what staff typed.
