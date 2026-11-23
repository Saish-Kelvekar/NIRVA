"""Checks for behaviour examples under review (data/behaviour_drafts.jsonl).

Behaviour examples teach NIRVA how to act (decline, admit uncertainty,
refer to an authoritative source). They have no source fact, so instead of
an answer-vs-fact check they get these rules:

Errors (the example cannot be approved or used):
  - system / user / assistant structure with non-empty content;
  - source_fact_id matches BEHAVIOURnnn;
  - the canonical system prompt (no legacy or unknown prompt);
  - status "needs_review" (drafts are never pre-approved);
  - example_id present and equal to make_example_id(source, question);
  - no duplicate example_id, and no duplicate question (normalised), either
    among behaviour examples or against knowledge draft questions;
  - the answer contains no URL, email address, price or phone-like number
    (behaviour answers must not invent contact details or prices).

Warnings (a person should look):
  - the same answer text used by more than one behaviour example;
  - near-duplicate questions (quality_checks thresholds).

The review manifest for these examples is data/behaviour_manifest.json,
maintained with the normal review tool:

    python ai/training/review_manifest.py --manifest data/behaviour_manifest.json \
        --drafts data/behaviour_drafts.jsonl sync | status | set ...

Usage:
    python ai/training/check_behaviour.py [--drafts FILE] [--manifest FILE] [--knowledge FILE ...]

Exit status: 0 when there are no errors (warnings allowed), 1 otherwise.
"""

import argparse
import re
import sys
from collections import Counter
from pathlib import Path

import quality_checks as qc
from pipeline_common import (
    BEHAVIOUR_DRAFTS_PATH,
    BEHAVIOUR_ID_PATTERN,
    BEHAVIOUR_MANIFEST_PATH,
    DRAFTS_PATH,
    answer_of,
    index_manifest,
    load_jsonl,
    load_manifest,
    make_example_id,
    message_errors,
    question_of,
    record_hash,
    system_prompt_kind,
)
from validate_facts import normalise_text

FORBIDDEN_IN_ANSWER = (
    (re.compile(r"https?://|\bwww\.", re.IGNORECASE), "a URL"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "an email address"),
    (re.compile(r"₹|\bRs\.?\s?\d|\bINR\b|\$\s?\d", re.IGNORECASE), "a price"),
    (re.compile(r"\+?\d[\d\s()-]{6,}\d"), "a phone-like number"),
)


def behaviour_record_errors(where, record):
    """Errors for one behaviour record on its own (empty list when valid)."""
    problems = message_errors(record)
    if problems:
        return [f"{where}: {'; '.join(problems)}"]
    errors = []
    source_id = record.get("source_fact_id")
    if not isinstance(source_id, str) or not BEHAVIOUR_ID_PATTERN.match(source_id):
        errors.append(f"{where}: source_fact_id {source_id!r} must look like BEHAVIOUR001")
    kind = system_prompt_kind(record)
    if kind != "canonical":
        errors.append(f"{where}: system prompt is {kind}; behaviour drafts must use the canonical prompt")
    if record.get("status") != "needs_review":
        errors.append(f"{where}: status must be 'needs_review' (got {record.get('status')!r})")
    example_id = record.get("example_id")
    if isinstance(source_id, str):
        expected = make_example_id(source_id, question_of(record))
        if not example_id:
            errors.append(f"{where}: missing example_id (expected {expected})")
        elif example_id != expected:
            errors.append(f"{where}: example_id {example_id} does not match its question (expected {expected})")
    answer = answer_of(record)
    for pattern, label in FORBIDDEN_IN_ANSWER:
        if pattern.search(answer):
            errors.append(f"{where}: answer contains {label}; behaviour answers must not give contact details or prices")
    return errors


def behaviour_errors(records, knowledge_questions=()):
    """Check (where, record) pairs. Returns (errors, warnings)."""
    errors, warnings = [], []
    ids, questions, answers = {}, {}, Counter()
    knowledge = {normalise_text(q) for q in knowledge_questions}
    for where, record in records:
        problems = behaviour_record_errors(where, record)
        errors += problems
        if message_errors(record):
            continue
        example_id = record.get("example_id")
        if example_id:
            if example_id in ids:
                errors.append(f"{where}: duplicate example_id {example_id} (also {ids[example_id]})")
            ids.setdefault(example_id, where)
        key = normalise_text(question_of(record))
        if key in questions:
            errors.append(f"{where}: duplicate question (also {questions[key]}): {question_of(record)}")
        questions.setdefault(key, where)
        if key in knowledge:
            errors.append(f"{where}: question duplicates a knowledge draft question: {question_of(record)}")
        answers[answer_of(record).strip()] += 1

    for answer, count in answers.items():
        if count > 1:
            warnings.append(f"the same answer is used by {count} behaviour examples: {answer[:80]!r}")

    examples = [{"example_id": r.get("example_id") or w, "source_id": r.get("source_fact_id", ""),
                 "question": question_of(r), "answer": answer_of(r), "kind": "behaviour", "where": w,
                 "id_explicit": True}
                for w, r in records if not message_errors(r)]
    for f in qc.near_duplicates(examples):
        warnings.append(f["message"])
    return errors, warnings


def manifest_report(records, manifest):
    """Return (counts, errors) for behaviour records against their manifest."""
    entries, errors = index_manifest(manifest)
    by_id = {r.get("example_id"): r for _, r in records if r.get("example_id")}
    counts = Counter(entry.get("decision") for entry in entries.values())
    missing = [i for i in by_id if i not in entries]
    orphaned = [i for i in entries if i not in by_id]
    stale = [i for i in by_id if i in entries and entries[i].get("content_hash") != record_hash(by_id[i])]
    errors += [f"behaviour example {i} is not in the behaviour manifest (run review_manifest.py sync)" for i in missing]
    errors += [f"behaviour manifest entry {i} has no matching behaviour example" for i in orphaned]
    errors += [f"behaviour example {i} changed after its manifest entry was made (stale)" for i in stale]
    return {"entries": len(entries), "decisions": counts, "missing": len(missing),
            "orphaned": len(orphaned), "stale": len(stale)}, errors


def parse_args(argv):
    parser = argparse.ArgumentParser(description="Check behaviour examples under review.")
    parser.add_argument("--drafts", type=Path, default=BEHAVIOUR_DRAFTS_PATH)
    parser.add_argument("--manifest", type=Path, default=BEHAVIOUR_MANIFEST_PATH)
    parser.add_argument("--knowledge", type=Path, nargs="*", default=[DRAFTS_PATH],
                        help="Knowledge draft files whose questions behaviour questions must not repeat")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if not args.drafts.exists():
        print(f"Behaviour drafts not found: {args.drafts}")
        return 1
    try:
        records = [(f"{args.drafts.name} line {n}", r) for n, r in load_jsonl(args.drafts)]
        knowledge = [question_of(r) for path in args.knowledge if path.exists()
                     for _, r in load_jsonl(path) if not message_errors(r)]
    except ValueError as error:
        print(f"Could not read input: {error}")
        return 1

    errors, warnings = behaviour_errors(records, knowledge)
    counts = None
    if args.manifest.exists():
        counts, manifest_errors = manifest_report(records, load_manifest(args.manifest))
        errors += manifest_errors

    print("\nNIRVA BEHAVIOUR CHECK")
    print("-" * 35)
    print("Behaviour examples:", len(records))
    print("Prompts:", dict(Counter(system_prompt_kind(r) for _, r in records if not message_errors(r))))
    if counts is None:
        print(f"Manifest: not found ({args.manifest}); run review_manifest.py sync")
    else:
        print("Manifest entries:", counts["entries"],
              "| approved:", counts["decisions"].get("approved", 0),
              "| rejected:", counts["decisions"].get("rejected", 0),
              "| unreviewed:", counts["decisions"].get("unreviewed", 0))
        print("Missing:", counts["missing"], "| stale:", counts["stale"], "| orphaned:", counts["orphaned"])

    if warnings:
        print("\nWarnings (review):")
        for warning in warnings:
            print("-", warning)
    if errors:
        print(f"\nBEHAVIOUR CHECK FAILED with {len(errors)} error(s):")
        for error in errors:
            print("-", error)
        return 1
    print("\nAll behaviour checks passed.")
    print("Only examples approved in the behaviour manifest enter final_train.jsonl "
          "(prepare_final_dataset.py default: --behaviour-source approved).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
