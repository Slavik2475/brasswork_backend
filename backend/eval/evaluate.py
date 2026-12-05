"""Score the drafter on the labelled sample and write output/eval.md.

    python -m eval.evaluate --offline
    python -m eval.evaluate                 # uses LLM_* from the environment

Only computed numbers are reported: tag precision/recall/F1 and exact-set match
against expected_tags, needs_review agreement against expected_needs_review,
the individual cases that went wrong, how much repeated runs change, and how
long a draft takes.
"""

import argparse
import json
import os
import statistics
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from pipeline import draft as drafting
from pipeline import offline_draft
from pipeline.loader import load_jsonl
from pipeline.schemas import ALLOWED_TAGS

RUNS = 3


def parse_args(argv=None):
    parser = argparse.ArgumentParser(prog="python -m eval.evaluate")
    parser.add_argument("--sample", default="data/labelled_sample.jsonl")
    parser.add_argument("--areas", default="data/areas.json")
    parser.add_argument("--out", default="output/eval.md")
    parser.add_argument("--offline", action="store_true", help="score the deterministic drafter")
    parser.add_argument("--runs", type=int, default=RUNS)
    return parser.parse_args(argv)


def load_areas(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def synthetic_record(sample: dict) -> dict:
    return {
        "application_id": sample.get("sample_id", ""),
        "submitted_at": "2026-12-01T10:00:00+05:30",
        "applicant": {"name": "", "email": "", "phone": "", "date_of_birth": "1990-01-01"},
        "requested_areas": [],
        "availability": {"timezone": "Asia/Kolkata", "windows": [], "notes": ""},
        "experience": sample.get("experience", ""),
        "project_idea": sample.get("project_idea", ""),
        "inductions": [],
    }


def draft_sample(sample, areas, as_of, offline, config):
    record = synthetic_record(sample)
    started = time.perf_counter()
    if offline:
        raw = offline_draft.draft(record["experience"], record["project_idea"], [], {})
        result = drafting.finalize(
            raw, record, [], [], drafted_by="offline", model="", as_of=as_of
        )
        return result, time.perf_counter() - started

    from pipeline.llm import LLMConfig, LLMError, chat_json
    from pipeline.run import prompt_messages

    try:
        raw = chat_json(prompt_messages(record, areas, as_of), config)
        result = drafting.finalize(
            raw, record, [], [], drafted_by="llm", model=config.model, as_of=as_of
        )
    except LLMError as exc:
        sys.stderr.write(f"{sample.get('sample_id')}: model failed ({exc}); using offline draft\n")
        raw = offline_draft.draft(record["experience"], record["project_idea"], [], {})
        result = drafting.finalize(
            raw,
            record,
            [],
            ["draft produced by the offline fallback after a model error"],
            drafted_by="offline",
            model="",
            as_of=as_of,
        )
    return result, time.perf_counter() - started


def score(rows):
    tag_tp = tag_fp = tag_fn = 0
    exact = 0
    per_tag = {tag: {"tp": 0, "fp": 0, "fn": 0} for tag in ALLOWED_TAGS}
    review = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    wrong_tags = []
    wrong_review = []

    for row in rows:
        expected = set(row["expected_tags"])
        got = set(row["tags"])
        if expected == got:
            exact += 1
        else:
            wrong_tags.append((row["sample_id"], sorted(expected), sorted(got)))
        tag_tp += len(expected & got)
        tag_fp += len(got - expected)
        tag_fn += len(expected - got)
        for tag in ALLOWED_TAGS:
            if tag in expected and tag in got:
                per_tag[tag]["tp"] += 1
            elif tag in got:
                per_tag[tag]["fp"] += 1
            elif tag in expected:
                per_tag[tag]["fn"] += 1

        expected_review = bool(row["expected_needs_review"])
        got_review = bool(row["needs_review"])
        if expected_review and got_review:
            review["tp"] += 1
        elif expected_review:
            review["fn"] += 1
            wrong_review.append((row["sample_id"], "should be flagged, was not"))
        elif got_review:
            review["fp"] += 1
            wrong_review.append((row["sample_id"], "flagged, should not be: " + "; ".join(row["review_reasons"])))
        else:
            review["tn"] += 1

    precision = tag_tp / (tag_tp + tag_fp) if tag_tp + tag_fp else 0.0
    recall = tag_tp / (tag_tp + tag_fn) if tag_tp + tag_fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    macro = []
    for tag, counts in per_tag.items():
        if counts["tp"] + counts["fp"] + counts["fn"] == 0:
            continue
        p = counts["tp"] / (counts["tp"] + counts["fp"]) if counts["tp"] + counts["fp"] else 0.0
        r = counts["tp"] / (counts["tp"] + counts["fn"]) if counts["tp"] + counts["fn"] else 0.0
        macro.append(2 * p * r / (p + r) if p + r else 0.0)
    review_precision = review["tp"] / (review["tp"] + review["fp"]) if review["tp"] + review["fp"] else 0.0
    review_recall = review["tp"] / (review["tp"] + review["fn"]) if review["tp"] + review["fn"] else 0.0
    return {
        "tag_tp": tag_tp,
        "tag_fp": tag_fp,
        "tag_fn": tag_fn,
        "tag_precision": precision,
        "tag_recall": recall,
        "tag_f1": f1,
        "tag_macro_f1": (sum(macro) / len(macro)) if macro else 0.0,
        "exact_match": exact / len(rows) if rows else 0.0,
        "per_tag": per_tag,
        "review": review,
        "review_precision": review_precision,
        "review_recall": review_recall,
        "review_accuracy": (review["tp"] + review["tn"]) / len(rows) if rows else 0.0,
        "wrong_tags": wrong_tags,
        "wrong_review": wrong_review,
    }


def jaccard(left, right) -> float:
    union = set(left) | set(right)
    if not union:
        return 1.0
    return len(set(left) & set(right)) / len(union)


def stability(runs):
    """How much the draft changes between identical runs."""
    tag_scores = []
    review_flips = 0
    pairs = 0
    base = runs[0]
    for other in runs[1:]:
        for left, right in zip(base, other):
            tag_scores.append(jaccard(left["tags"], right["tags"]))
            pairs += 1
            review_flips += int(bool(left["needs_review"]) != bool(right["needs_review"]))
    return {
        "tag_jaccard": statistics.fmean(tag_scores) if tag_scores else 1.0,
        "review_flip_rate": review_flips / pairs if pairs else 0.0,
        "pairs": pairs,
    }


def percentile(values, fraction):
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, int(round(fraction * (len(ordered) - 1)))))
    return ordered[index]


def render(mode, model, rows, metrics, stability_metrics, latencies, sample_path):
    lines = []
    lines.append("# Drafting evaluation\n")
    lines.append(f"- Command: `python -m eval.evaluate{' --offline' if mode == 'offline' else ''}`")
    lines.append(f"- Mode: **{mode}**" + (f" (`{model}`)" if model else ""))
    lines.append(f"- Sample: `{sample_path}` ({len(rows)} labelled applications)")
    lines.append(f"- Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC")
    lines.append(f"- Python: {sys.version.split()[0]} on {sys.platform}")
    lines.append("- Repeat runs for stability: %d" % len(latencies["runs"]))
    lines.append("")

    lines.append("## Tags\n")
    lines.append("| Measure | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| Exact tag-set match | {metrics['exact_match']:.3f} ({round(metrics['exact_match'] * len(rows))}/{len(rows)}) |")
    lines.append(f"| Micro precision | {metrics['tag_precision']:.3f} |")
    lines.append(f"| Micro recall | {metrics['tag_recall']:.3f} |")
    lines.append(f"| Micro F1 | {metrics['tag_f1']:.3f} |")
    lines.append(f"| Macro F1 (labels present in the sample) | {metrics['tag_macro_f1']:.3f} |")
    lines.append(f"| True positives / false positives / false negatives | {metrics['tag_tp']} / {metrics['tag_fp']} / {metrics['tag_fn']} |")
    lines.append("")
    lines.append("Per label (only labels that occur in the sample or in a draft):\n")
    lines.append("| Label | TP | FP | FN |")
    lines.append("| --- | --- | --- | --- |")
    for tag, counts in metrics["per_tag"].items():
        if counts["tp"] + counts["fp"] + counts["fn"]:
            lines.append(f"| {tag} | {counts['tp']} | {counts['fp']} | {counts['fn']} |")
    lines.append("")

    if metrics["wrong_tags"]:
        lines.append("Cases where the tag set was wrong:\n")
        lines.append("| Sample | Expected | Drafted |")
        lines.append("| --- | --- | --- |")
        for sample_id, expected, got in metrics["wrong_tags"]:
            lines.append(f"| {sample_id} | {', '.join(expected) or '(none)'} | {', '.join(got) or '(none)'} |")
    else:
        lines.append("Every tag set matched.")
    lines.append("")

    lines.append("## Needs-review flag\n")
    review = metrics["review"]
    lines.append("| Measure | Value |")
    lines.append("| --- | --- |")
    lines.append(f"| Agreement with expected flag | {metrics['review_accuracy']:.3f} |")
    lines.append(f"| Precision | {metrics['review_precision']:.3f} |")
    lines.append(f"| Recall | {metrics['review_recall']:.3f} |")
    lines.append(f"| TP / FP / FN / TN | {review['tp']} / {review['fp']} / {review['fn']} / {review['tn']} |")
    lines.append("")
    if metrics["wrong_review"]:
        lines.append("Cases that disagreed:\n")
        lines.append("| Sample | What happened |")
        lines.append("| --- | --- |")
        for sample_id, description in metrics["wrong_review"]:
            lines.append(f"| {sample_id} | {description} |")
    else:
        lines.append("Every needs-review flag matched.")
    lines.append("")

    lines.append("## Run-to-run change\n")
    lines.append(f"- Mean tag-set Jaccard between repeated runs: {stability_metrics['tag_jaccard']:.3f} (1.000 means identical)")
    lines.append(f"- Needs-review flag flip rate between runs: {stability_metrics['review_flip_rate']:.3f}")
    lines.append(f"- Compared pairs: {stability_metrics['pairs']}")
    if mode == "offline":
        lines.append("- The offline drafter has no sampling, so repeats are identical by construction.")
    lines.append("")

    lines.append("## Latency\n")
    lines.append("| Measure | Seconds per draft |")
    lines.append("| --- | --- |")
    lines.append(f"| p50 | {latencies['p50']:.3f} |")
    lines.append(f"| p90 | {latencies['p90']:.3f} |")
    lines.append(f"| max | {latencies['max']:.3f} |")
    lines.append(f"| mean | {latencies['mean']:.3f} |")
    if mode == "offline":
        lines.append("\nOffline latency is local CPU time only; no network round trip is included.")
    lines.append("")

    drafts_by_id = {row["sample_id"]: row for row in rows}
    lines.append("## Drafted output\n")
    for sample_id in sorted(drafts_by_id):
        row = drafts_by_id[sample_id]
        mark = "ok" if set(row["tags"]) == set(row["expected_tags"]) else "wrong tags"
        lines.append(
            f"- **{sample_id}** ({mark}): {', '.join(row['tags']) or '(no tags)'}"
            f" — needs review: {str(row['needs_review']).lower()}"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv=None) -> int:
    args = parse_args(argv)
    load_dotenv()
    sample = load_jsonl(Path(args.sample))
    if not sample:
        sys.stderr.write(f"error: no rows in {args.sample}\n")
        return 2
    areas = load_areas(args.areas)
    as_of = date.fromisoformat(str(areas.get("as_of", "2026-12-01")))

    config = None
    model = ""
    if not args.offline:
        from pipeline.llm import LLMConfig, LLMError

        try:
            config = LLMConfig.from_env()
        except LLMError as exc:
            sys.stderr.write(f"error: {exc}\n")
            return 2
        model = config.model

    runs = []
    run_durations = []
    for run_index in range(max(1, args.runs)):
        started = time.perf_counter()
        rows = []
        for entry in sample:
            result, _elapsed = draft_sample(entry, areas, as_of, args.offline, config)
            rows.append(
                {
                    "sample_id": entry.get("sample_id", ""),
                    "expected_tags": [tag for tag in entry.get("expected_tags", []) if tag in ALLOWED_TAGS],
                    "expected_needs_review": bool(entry.get("expected_needs_review")),
                    "tags": result["tags"],
                    "needs_review": result["needs_review"],
                    "review_reasons": result["review_reasons"],
                    "summary": result["summary"],
                    "drafted_by": result["drafted_by"],
                }
            )
        run_durations.append(time.perf_counter() - started)
        runs.append(rows)

    per_draft = [duration / len(sample) for duration in run_durations]
    latencies = {
        "p50": percentile(per_draft, 0.5),
        "p90": percentile(per_draft, 0.9),
        "max": max(per_draft),
        "mean": statistics.fmean(per_draft),
        "runs": run_durations,
    }

    metrics = score(runs[0])
    stability_metrics = stability(runs)
    text = render(
        "offline" if args.offline else "model",
        model,
        runs[0],
        metrics,
        stability_metrics,
        latencies,
        args.sample,
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8", newline="\n")
    print(f"exact tag match {metrics['exact_match']:.3f}, tag F1 {metrics['tag_f1']:.3f}, "
          f"needs-review agreement {metrics['review_accuracy']:.3f}")
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
