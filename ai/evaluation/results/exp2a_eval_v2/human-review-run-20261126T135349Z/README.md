# NIRVA Experiment 2A held-out evaluation: human-review package

This package is a read-only review copy generated from the frozen Experiment 2A evaluation run. No model was run to create it, and the source results directory was not modified.

## Source

- Run: `ai/evaluation/results/exp2a_eval_v2/run-20261126T135349Z/`
- Dataset: `data/nirva_eval_v2.json`
- Grading: `data/nirva_eval_v2_grading.json`
- Questions: 11 of 11
- Models reviewed: 4, blinded as Model A through Model D

## What to read

1. `review_protocol.md` — the grading rules and workflow.
2. `review_packet.md` — questions, reference answers, exact criteria, and blinded answers.
3. `review_sheet.json` or `review_sheet.csv` — the blank review forms.
4. `automated_hints.md` — automated pattern hints, in a separate appendix.

Do not open `model_mapping.json` until all verdicts are recorded.

## Submission

Copy `review_sheet.json` to a separate writable file, for example `review_submission.json`, then fill:

- `reviewer`
- `reviewed_on`
- each model's `verdict` as `"pass"` or `"fail"`
- `failed_criteria` using the exact criterion text from the grading file
- `notes` with evidence from the answer

Do not edit the package files or the source results directory.

## Important

Automated checks never award a pass. A missing automated signal is a hint, not a verdict. The human reviewer must apply the full grading criteria to every answer.
