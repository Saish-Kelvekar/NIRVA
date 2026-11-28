# Exp2A Human Review Workflow

## Files

- Original blank sheet, read-only: `ai/evaluation/results/exp2a_eval_v2/human-review-run-20261126T135349Z/review_sheet.json`
- Working submission: `ai/evaluation/results/exp2a_eval_v2/review-work-20261126T135349Z/review_submission.json`
- Sealed mapping: `ai/evaluation/results/exp2a_eval_v2/human-review-run-20261126T135349Z/model_mapping.json` — do not open until all 44 cells are complete.

The original package and source evaluation are not modified by this workflow.

## Recording a review

Each cell has four fields:

```json
{
  "verdict": "fail",
  "missing_must_include": ["<exact must_include criterion text>"],
  "must_not_violations": ["<exact must_not criterion text>"],
  "explanation": "<specific evidence from the answer and why it determines the verdict>"
}
```

Use `"pass"` or `"fail"` for `verdict`.

- `missing_must_include`: list exact `must_include` criteria from that question that are absent or not substantively met. Copy the criterion text exactly from the item's `must_include` array.
- `must_not_violations`: list exact `must_not` criteria from that question that occur. Copy the criterion text exactly from the item's `must_not` array.
- `explanation`: required for every cell. State the evidence and reasoning for the verdict.

A pass must have both lists empty:

```json
{
  "verdict": "pass",
  "missing_must_include": [],
  "must_not_violations": [],
  "explanation": "<why every must-include is met and no must-not occurs>"
}
```

A fail may list one or both kinds of problem. A fail based only on an unsupported extra claim can keep both lists empty, but the explanation must justify the fail.

Do not edit the reference `must_include` and `must_not` arrays in the submission. They are copied from the frozen grading and the validator checks them.

Set top-level `reviewer` and `reviewed_on` if desired. They are reported by the validator and currently only produce warnings when empty.

## Validate the completed submission

Run from the project root:

```powershell
ai\.venv\Scripts\python.exe ai\evaluation\results\exp2a_eval_v2\review-work-20261126T135349Z\validate_review_submission.py
```

A complete, valid submission prints `SUBMISSION VALID` and exits with code `0`. An incomplete or malformed submission prints `SUBMISSION INVALID` with specific cells and exits with code `1`.

The validator never reads `model_mapping.json` and does not reveal model identities.
