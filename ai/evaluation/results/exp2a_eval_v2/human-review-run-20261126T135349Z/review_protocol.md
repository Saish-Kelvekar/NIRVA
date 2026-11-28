# Review protocol

## Pass rule

An answer passes only when:

1. Every `must_include` criterion is substantively present; and
2. No `must_not` criterion occurs.

A reference answer is an example, not an exact string. Supporting detail may differ if it remains accurate and grounded. Any knowledge claim beyond the reference must be supported by a verified fact.

## Marking

For each question and model:

- Write `pass` or `fail`.
- List every failed criterion using the exact criterion text from `criteria/nirva_eval_v2_grading.json`.
- Record the answer evidence in `notes`.
- Treat `must_not` items as failures when they occur, even if the rest of the answer is good.
- Do not infer a pass from the automated hints appendix.

## Workflow

1. Grade one question at a time, all four blinded models.
2. Do not open `model_mapping.json` until all 44 verdicts are complete.
3. After grading, open the mapping only to interpret the results.
4. Preserve the package and source run unchanged.

## Held-out restriction

These 11 items are held-out evaluation data. Never use them for training or checkpoint selection, and do not treat this review as permission to change the frozen evaluation inputs.
