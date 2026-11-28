"""Validate a completed blinded human-review submission.

This validator never reads model_mapping.json. It checks completeness against
the frozen grading criteria and keeps all reporting in blinded model labels.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

WORK_DIR = Path(__file__).resolve().parent
PACKAGE_DIR = WORK_DIR.parent / "human-review-run-20261126T135349Z"
DEFAULT_SUBMISSION = WORK_DIR / "review_submission.json"
DEFAULT_GRADING = PACKAGE_DIR / "criteria" / "nirva_eval_v2_grading.json"
MODEL_KEYS = ["model_a", "model_b", "model_c", "model_d"]


def sha256_file(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sha256_lf(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require_string_list(value, label, errors):
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        errors.append(f"{label}: must be a list of strings")
        return []
    if len(value) != len(set(value)):
        errors.append(f"{label}: duplicate criteria are not allowed")
    return value


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate a completed blinded review submission.")
    parser.add_argument("--submission", type=Path, default=DEFAULT_SUBMISSION)
    parser.add_argument("--grading", type=Path, default=DEFAULT_GRADING)
    args = parser.parse_args(argv)

    errors = []
    warnings = []
    if not args.submission.exists():
        print(f"SUBMISSION INVALID\n- submission not found: {args.submission}")
        return 1
    if not args.grading.exists():
        print(f"SUBMISSION INVALID\n- grading file not found: {args.grading}")
        return 1

    submission = load_json(args.submission)
    grading = load_json(args.grading)
    grading_by_id = {item["id"]: item for item in grading["items"]}
    expected_ids = [item["id"] for item in grading["items"]]

    review_sheet = PACKAGE_DIR / "review_sheet.json"
    if review_sheet.exists() and submission.get("derived_from_sha256") != sha256_file(review_sheet):
        errors.append("derived_from_sha256 does not match the original review_sheet.json")
    if submission.get("grading_sha256_lf") != sha256_lf(args.grading):
        errors.append("grading_sha256_lf does not match the grading file used for validation")
    if not submission.get("reviewer"):
        warnings.append("reviewer is empty")
    if not submission.get("reviewed_on"):
        warnings.append("reviewed_on is empty")

    items = submission.get("items")
    if not isinstance(items, list):
        print("SUBMISSION INVALID\n- items must be a list")
        return 1
    if len(items) != 11:
        errors.append(f"expected 11 items, found {len(items)}")

    ids = [item.get("id") for item in items if isinstance(item, dict)]
    if sorted(ids) != sorted(expected_ids):
        errors.append(f"item ids differ from grading: {ids}")

    cells = 0
    counts = {key: {"pass": 0, "fail": 0} for key in MODEL_KEYS}
    for item in items:
        if not isinstance(item, dict):
            errors.append("an item is not an object")
            continue
        item_id = item.get("id")
        if item_id not in grading_by_id:
            errors.append(f"unknown question id: {item_id}")
            continue
        expected = grading_by_id[item_id]
        if item.get("category") != expected["category"]:
            errors.append(f"Q{item_id}: category differs from grading")
        if item.get("dimension") != expected["dimension"]:
            errors.append(f"Q{item_id}: dimension differs from grading")
        if item.get("must_include") != expected["must_include"]:
            errors.append(f"Q{item_id}: must_include differs from grading")
        if item.get("must_not") != expected["must_not"]:
            errors.append(f"Q{item_id}: must_not differs from grading")

        extra = set(item) - {"id", "category", "dimension", "must_include", "must_not", *MODEL_KEYS}
        if extra:
            errors.append(f"Q{item_id}: unexpected keys: {sorted(extra)}")
        for key in MODEL_KEYS:
            cell = item.get(key)
            label = f"Q{item_id} {key}"
            if not isinstance(cell, dict):
                errors.append(f"{label}: missing review cell")
                continue
            cells += 1
            expected_keys = {"verdict", "missing_must_include", "must_not_violations", "explanation"}
            extra_cell = set(cell) - expected_keys
            if extra_cell:
                errors.append(f"{label}: unexpected keys: {sorted(extra_cell)}")
            verdict = cell.get("verdict")
            if verdict not in ("pass", "fail"):
                errors.append(f"{label}: verdict must be 'pass' or 'fail' (found {verdict!r})")
                continue
            counts[key][verdict] += 1
            missing = require_string_list(cell.get("missing_must_include"), f"{label} missing_must_include", errors)
            violations = require_string_list(cell.get("must_not_violations"), f"{label} must_not_violations", errors)
            for criterion in missing:
                if criterion not in expected["must_include"]:
                    errors.append(f"{label}: missing_must_include is not an exact must_include criterion: {criterion!r}")
            for criterion in violations:
                if criterion not in expected["must_not"]:
                    errors.append(f"{label}: must_not_violations is not an exact must_not criterion: {criterion!r}")
            explanation = cell.get("explanation")
            if not isinstance(explanation, str) or not explanation.strip():
                errors.append(f"{label}: explanation is required")
            if verdict == "pass" and (missing or violations):
                errors.append(f"{label}: pass verdict cannot contain missing criteria or must-not violations")

    if cells != 44:
        errors.append(f"expected 44 review cells, found {cells}")

    if errors:
        print("SUBMISSION INVALID")
        for error in errors[:100]:
            print(f"- {error}")
        if len(errors) > 100:
            print(f"- ... {len(errors) - 100} more errors")
        for warning in warnings:
            print(f"WARNING: {warning}")
        return 1

    print("SUBMISSION VALID")
    print(json.dumps({
        "items": len(items),
        "review_cells": cells,
        "verdicts": counts,
        "reviewer": submission.get("reviewer"),
        "reviewed_on": submission.get("reviewed_on"),
        "warnings": warnings,
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
