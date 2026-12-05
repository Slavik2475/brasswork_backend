# Drafting evaluation

- Command: `python -m eval.evaluate --offline`
- Mode: **offline**
- Sample: `data/labelled_sample.jsonl` (30 labelled applications)
- Generated: 2026-12-04 23:35:28 UTC
- Python: 3.14.7 on win32
- Repeat runs for stability: 3

## Tags

| Measure | Value |
| --- | --- |
| Exact tag-set match | 0.967 (29/30) |
| Micro precision | 1.000 |
| Micro recall | 0.976 |
| Micro F1 | 0.988 |
| Macro F1 (labels present in the sample) | 0.992 |
| True positives / false positives / false negatives | 41 / 0 / 1 |

Per label (only labels that occur in the sample or in a draft):

| Label | TP | FP | FN |
| --- | --- | --- | --- |
| woodworking | 5 | 0 | 0 |
| electronics | 6 | 0 | 0 |
| 3d_printing | 6 | 0 | 0 |
| textiles | 5 | 0 | 0 |
| metalwork | 6 | 0 | 0 |
| software | 5 | 0 | 0 |
| repair | 8 | 0 | 1 |

Cases where the tag set was wrong:

| Sample | Expected | Drafted |
| --- | --- | --- |
| S30 | electronics, repair | electronics |

## Needs-review flag

| Measure | Value |
| --- | --- |
| Agreement with expected flag | 1.000 |
| Precision | 1.000 |
| Recall | 1.000 |
| TP / FP / FN / TN | 4 / 0 / 0 / 26 |

Every needs-review flag matched.

## Run-to-run change

- Mean tag-set Jaccard between repeated runs: 1.000 (1.000 means identical)
- Needs-review flag flip rate between runs: 0.000
- Compared pairs: 60
- The offline drafter has no sampling, so repeats are identical by construction.

## Latency

| Measure | Seconds per draft |
| --- | --- |
| p50 | 0.001 |
| p90 | 0.001 |
| max | 0.001 |
| mean | 0.001 |

Offline latency is local CPU time only; no network round trip is included.

## Drafted output

- **S01** (ok): repair — needs review: false
- **S02** (ok): 3d_printing, software — needs review: false
- **S03** (ok): repair — needs review: false
- **S04** (ok): electronics, repair — needs review: false
- **S05** (ok): software — needs review: false
- **S06** (ok): software — needs review: false
- **S07** (ok): textiles — needs review: false
- **S08** (ok): repair — needs review: false
- **S09** (ok): metalwork, repair — needs review: false
- **S10** (ok): 3d_printing — needs review: false
- **S11** (ok): woodworking, electronics — needs review: false
- **S12** (ok): electronics, metalwork — needs review: false
- **S13** (ok): metalwork — needs review: false
- **S14** (ok): textiles, software — needs review: false
- **S15** (ok): 3d_printing, textiles — needs review: false
- **S16** (ok): electronics, 3d_printing — needs review: false
- **S17** (ok): repair — needs review: false
- **S18** (ok): 3d_printing, metalwork — needs review: false
- **S19** (ok): metalwork, repair — needs review: false
- **S20** (ok): textiles, software — needs review: false
- **S21** (ok): woodworking — needs review: false
- **S22** (ok): electronics, repair — needs review: false
- **S23** (ok): woodworking — needs review: false
- **S24** (ok): woodworking — needs review: false
- **S25** (ok): textiles — needs review: false
- **S26** (ok): metalwork — needs review: false
- **S27** (ok): (no tags) — needs review: true
- **S28** (ok): woodworking — needs review: true
- **S29** (ok): 3d_printing — needs review: true
- **S30** (wrong tags): electronics — needs review: true
