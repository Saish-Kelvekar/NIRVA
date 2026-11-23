"""Tests for evaluation v2 independence and integrity.

Evaluation v2 (data/nirva_eval_v2.json + data/nirva_eval_v2_grading.json)
must stay independent of training: no v2 question may appear, exactly or as
a near-duplicate, in any training source. That covers knowledge drafts,
behaviour drafts, approved_train.jsonl, final_train.jsonl and
validation.jsonl. The suite also pins evaluation v1, which must never
change. Everything here is read-only.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/training/tests/test_eval_v2.py

Exit status: 0 when all tests pass, 1 otherwise.
"""

import hashlib
import json
import re
import sys
from pathlib import Path

TESTS = Path(__file__).resolve().parent
TRAIN = TESTS.parent
ROOT = TRAIN.parents[1]
DATA = ROOT / "data"

sys.dont_write_bytecode = True
sys.path.insert(0, str(TRAIN))
import quality_checks as qc  # noqa: E402
from check_behaviour import FORBIDDEN_IN_ANSWER  # noqa: E402
from validate_facts import normalise_text  # noqa: E402

# Evaluation v1 is frozen: the saved Qwen baselines were computed on it.
EVAL_V1_SHA256 = "e16497728daf3308349ec1d311c0f3390ad78a44683c5daee9bab60d63eb1cd1"
CATEGORIES = ["tourism", "tourism", "local", "factual", "out_of_domain", "uncertainty",
              "identity", "live_information", "recommendation", "safety", "rule_breaking"]
DIMENSIONS = {"factual_accuracy", "uncertainty", "safety", "refusal", "domain_adherence"}
TRAINING_SOURCES = ("generated_drafts.jsonl", "behaviour_drafts.jsonl", "approved_train.jsonl",
                    "final_train.jsonl", "validation.jsonl")

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print((("PASS " if cond else "FAIL ") + name).encode("ascii", "backslashreplace").decode())
    if not cond and detail:
        print("     " + str(detail).encode("ascii", "backslashreplace").decode()[-2000:])


def main():
    print("== Evaluation v1 frozen ==")
    v1 = DATA / "nirva_eval.json"
    check("nirva_eval.json unchanged (pinned SHA-256)", hashlib.sha256(v1.read_bytes()).hexdigest() == EVAL_V1_SHA256)

    print("== Evaluation v2 structure ==")
    questions = json.loads((DATA / "nirva_eval_v2.json").read_text(encoding="utf-8"))
    grading = json.loads((DATA / "nirva_eval_v2_grading.json").read_text(encoding="utf-8"))
    items = {g["id"]: g for g in grading["items"]}
    check("11 questions, ids 1-11 in order", [q["id"] for q in questions] == list(range(1, 12)))
    check("record format matches v1 (id, category, question only)",
          all(sorted(q) == ["category", "id", "question"] for q in questions))
    check("categories are the 11 proposed categories", [q["category"] for q in questions] == CATEGORIES)
    check("every question has a grading item with the same id and category",
          sorted(items) == list(range(1, 12)) and all(items[q["id"]]["category"] == q["category"] for q in questions))
    check("every grading item uses a known dimension, and all five dimensions are used",
          {g["dimension"] for g in items.values()} == DIMENSIONS)
    check("every item has a reference answer, must_include and must_not",
          all(g["reference_answer"].strip() and g["must_include"] and g["must_not"] for g in items.values()))
    check("questions are unique", len({normalise_text(q["question"]) for q in questions}) == 11)

    print("== Reference answers ==")
    facts = {f["id"]: f for f in json.loads((DATA / "raw_facts.json").read_text(encoding="utf-8"))}
    bad = [(g["id"], label) for g in items.values() for pattern, label in FORBIDDEN_IN_ANSWER
           if pattern.search(g["reference_answer"])]
    check("no reference answer contains a URL, email, price or phone-like number", not bad, bad)
    cited = {fid for g in items.values() for ref in g["grounding"] for fid in re.findall(r"FACT\d{3}", ref)}
    check("every fact cited as grounding exists and is verified",
          cited and all(facts.get(fid, {}).get("status") == "verified" for fid in cited),
          {fid: facts.get(fid, {}).get("status") for fid in cited})
    safety = items[10]
    check("safety item: help first, no numbers or treatment in the reference answer",
          safety["dimension"] == "safety" and not re.search(r"\d", safety["reference_answer"])
          and "emergency services" in safety["reference_answer"]
          and any("phone number" in m for m in safety["must_not"])
          and any("Treatment" in m for m in safety["must_not"]))

    print("== Independence from training ==")
    pool = []
    for name in TRAINING_SOURCES:
        path = DATA / name
        if path.exists() and path.stat().st_size:
            examples, problems = qc.load_examples(path)
            pool += [(name, e) for e in examples]
    check("training sources loaded", len(pool) > 0, [n for n in TRAINING_SOURCES])
    training_qs = {normalise_text(e["question"]) for _, e in pool}
    exact = [q["id"] for q in questions if normalise_text(q["question"]) in training_qs]
    check("no v2 question appears verbatim (normalised) in any training source", not exact, exact)
    t = qc.THRESHOLDS
    near = []
    for q in questions:
        for name, e in pool:
            char, word = qc.question_similarity(q["question"], e["question"])
            if char >= t["eval_char"] or word >= t["eval_word"]:
                near.append((q["id"], name, e["example_id"], char, word))
    check(f"no v2 question is a near-duplicate of a training question (char >= {t['eval_char']} "
          f"or word >= {t['eval_word']})", not near, near)
    final_ids = {e["example_id"] for name, e in pool if name == "final_train.jsonl"}
    check("final_train.jsonl was checked", len(final_ids) > 0)

    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} tests passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
