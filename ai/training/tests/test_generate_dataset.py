"""Tests for generate_dataset.py: --fact-id targeting and untargeted runs.

The generator runs as a subprocess on temporary copies of the frozen Stage 0
fixture facts and drafts (plus a few synthetic fact records), so results do
not drift as the live data grows. One test runs an invalid target against
the real default paths to prove that a rejected run writes nothing.

Untargeted behaviour (documented, see data/sources.md section 6.7): with no
--fact-id, every verified fact that has question templates is used, and only
drafts not already in the existing draft file are written. Against the
Stage 0 drafts this produces 10 drafts: the 8 Day 3 questions for
FACT016-FACT019 plus the FACT009 and FACT010 replacement questions, whose
earlier versions were rejected in review.

Nothing in data/ is written.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/training/tests/test_generate_dataset.py

Exit status: 0 when all tests pass, 1 otherwise.
"""

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
TRAIN = TESTS.parent
ROOT = TRAIN.parents[1]
DATA = ROOT / "data"
FIXTURES = TESTS / "fixtures" / "baseline_2026-11-20"
PY = sys.executable

sys.dont_write_bytecode = True
sys.path.insert(0, str(TRAIN))
sys.path.insert(0, str(TESTS))
import generate_dataset as gd  # noqa: E402
from pipeline_common import CANONICAL_SYSTEM_PROMPT, make_example_id  # noqa: E402
from test_golden import diff_checksums, tree_checksums  # noqa: E402

DAY3_TARGETS = ("FACT016", "FACT017", "FACT018", "FACT019")

# The FACT009 / FACT010 templates that replaced the two questions rejected
# in review (FACT009-9606af01, FACT010-a4b9ebb6). They have not been
# generated yet, so an untargeted run picks them up.
REPLACEMENT_TEMPLATES = {
    "FACT009-c37ef952": "What is notable about hornbill diversity in Dandeli?",
    "FACT010-41393b75": "What natural feature can visitors see at Syntheri Rocks?",
}

results = []
WORK = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)
    if not cond and detail:
        print("     " + str(detail).encode("ascii", "backslashreplace").decode())


def run(*args):
    p = subprocess.run([PY, "-B", str(TRAIN / "generate_dataset.py"), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def rjsonl(path):
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def workdir(extra_facts=(), status_overrides=None, existing="empty"):
    """Temp dir with fixture facts (plus synthetic facts) and an existing-drafts file.

    existing: "empty" (nothing skipped) or "baseline" (the 30 Stage 0 drafts).
    """
    d = Path(tempfile.mkdtemp(dir=WORK))
    facts = json.loads((FIXTURES / "raw_facts.json").read_text(encoding="utf-8"))
    for fact in facts:
        if status_overrides and fact["id"] in status_overrides:
            fact["status"] = status_overrides[fact["id"]]
    facts += list(extra_facts)
    (d / "facts.json").write_text(json.dumps(facts, ensure_ascii=False, indent=2), encoding="utf-8")
    if existing == "baseline":
        shutil.copy2(FIXTURES / "generated_drafts.jsonl", d / "existing.jsonl")
    else:
        (d / "existing.jsonl").write_text("", encoding="utf-8")
    return d


def generate(d, *targets, extra=()):
    args = ["--facts", d / "facts.json", "--existing", d / "existing.jsonl", "--output", d / "out.jsonl"]
    for t in targets:
        args += ["--fact-id", t]
    return run(*args, *extra)


def synthetic_fact(fid, status="verified"):
    return {"id": fid, "category": "attractions", "fact": f"Synthetic test fact {fid}.",
            "source": "Test Publisher", "source_url": "https://example.org/", "confidence": "high",
            "time_sensitive": False, "status": status}


def fixture_facts():
    return {f["id"]: f for f in json.loads((FIXTURES / "raw_facts.json").read_text(encoding="utf-8"))}


def assert_rejected(name, d, code, out, *expected_messages):
    """A rejected run: exit 1, every expected error printed, no output, temp inputs unchanged."""
    check(f"{name}: exit 1 with 'Target fact validation failed'",
          code == 1 and "Target fact validation failed; no drafts generated." in out, out)
    missing = [m for m in expected_messages if m not in out]
    check(f"{name}: every error is reported", not missing, f"missing {missing} in: {out}")
    check(f"{name}: no output file written", not (d / "out.jsonl").exists())


# ---------------------------------------------------------------------------
# Valid targeting
# ---------------------------------------------------------------------------

def test_valid_targeting():
    print("== Valid --fact-id targeting ==")
    facts = fixture_facts()

    d = workdir()
    code, out = generate(d, "FACT016", "FACT018")
    drafts = rjsonl(d / "out.jsonl") if code == 0 else []
    check("two targets -> exit 0, exactly 4 drafts (2 templates each)", code == 0 and len(drafts) == 4, out)
    check("only the requested facts appear", {r["source_fact_id"] for r in drafts} == {"FACT016", "FACT018"})
    check("questions are exactly those facts' templates",
          sorted(r["messages"][1]["content"] for r in drafts)
          == sorted(gd.QUESTION_TEMPLATES["FACT016"] + gd.QUESTION_TEMPLATES["FACT018"]))
    check("answers equal the fact text verbatim",
          drafts and all(r["messages"][2]["content"] == facts[r["source_fact_id"]]["fact"] for r in drafts))
    check("IDs follow make_example_id; status needs_review; canonical prompt",
          drafts and all(r["example_id"] == make_example_id(r["source_fact_id"], r["messages"][1]["content"])
                         and r["status"] == "needs_review"
                         and r["messages"][0]["content"] == CANONICAL_SYSTEM_PROMPT for r in drafts))
    check("output reports only the targeted facts", "Verified facts processed: 2" in out
          and "Skipping" not in out and "No question templates" not in out, out)

    d = workdir()
    code, out = generate(d, *DAY3_TARGETS)
    drafts = rjsonl(d / "out.jsonl") if code == 0 else []
    check("Day 3 targets -> exactly 8 drafts, FACT016-FACT019 only",
          code == 0 and len(drafts) == 8 and {r["source_fact_id"] for r in drafts} == set(DAY3_TARGETS), out)

    d = workdir()
    code, out = generate(d, "FACT016", extra=["--dry-run"])
    check("--dry-run with a valid target writes nothing",
          code == 0 and "New draft examples: 2" in out and not (d / "out.jsonl").exists(), out)

    d = workdir()
    first_code, _ = generate(d, "FACT016")
    (d / "existing.jsonl").write_bytes((d / "out.jsonl").read_bytes())
    (d / "out.jsonl").unlink()
    code, out = generate(d, "FACT016")
    check("targeted run skips drafts already in the existing file",
          first_code == 0 and code == 0 and "Skipped (already in existing drafts): 2" in out
          and not (d / "out.jsonl").exists(), out)


# ---------------------------------------------------------------------------
# Rejected targets
# ---------------------------------------------------------------------------

def test_rejected_targets():
    print("== Rejected --fact-id targets ==")
    d = workdir()
    code, out = generate(d, "FACT999")
    assert_rejected("unknown fact ID", d, code, out, "Fact ID 'FACT999' not found in fact store.")

    d = workdir()
    code, out = generate(d, "FACT005")
    assert_rejected("needs_review fact", d, code, out,
                    "Fact ID 'FACT005' has status 'needs_review', expected 'verified'.")

    d = workdir(status_overrides={"FACT017": "rejected"})
    code, out = generate(d, "FACT017")
    assert_rejected("rejected fact (with 2 templates)", d, code, out,
                    "Fact ID 'FACT017' has status 'rejected', expected 'verified'.")

    d = workdir(extra_facts=[synthetic_fact("FACT900")])
    code, out = generate(d, "FACT900")
    assert_rejected("verified fact with 0 templates", d, code, out,
                    "Fact ID 'FACT900' has 0 question template(s), expected exactly 2.")

    d = workdir()
    code, out = generate(d, "FACT016", "FACT017", "FACT016")
    assert_rejected("duplicate fact ID", d, code, out, "Fact ID 'FACT016' is given more than once.")
    check("duplicate fact ID: reported once, not per repetition", out.count("given more than once") == 1, out)

    d = workdir(extra_facts=[synthetic_fact("FACT900")])
    code, out = generate(d, "FACT016", "FACT999", "FACT005", "FACT900", "FACT017")
    assert_rejected("mixed valid/invalid list", d, code, out,
                    "Fact ID 'FACT999' not found in fact store.",
                    "Fact ID 'FACT005' has status 'needs_review', expected 'verified'.",
                    "Fact ID 'FACT900' has 0 question template(s), expected exactly 2.")
    check("mixed list: valid targets are not generated either",
          "New draft examples" not in out and "Draft generation completed" not in out, out)

    # Exactly two templates: 1 and 3 must both fail. QUESTION_TEMPLATES is a
    # module constant, so these use the function directly with a patched copy.
    facts = {**fixture_facts(), "FACT900": synthetic_fact("FACT900"), "FACT901": synthetic_fact("FACT901")}
    saved = dict(gd.QUESTION_TEMPLATES)
    try:
        gd.QUESTION_TEMPLATES["FACT900"] = ["Only one question?"]
        gd.QUESTION_TEMPLATES["FACT901"] = ["Q one?", "Q two?", "Q three?"]
        errors = gd.validate_target_facts(["FACT900", "FACT901", "FACT016"], facts)
    finally:
        gd.QUESTION_TEMPLATES.clear()
        gd.QUESTION_TEMPLATES.update(saved)
    check("verified fact with 1 template -> rejected",
          "Fact ID 'FACT900' has 1 question template(s), expected exactly 2." in errors, errors)
    check("verified fact with 3 templates -> rejected",
          "Fact ID 'FACT901' has 3 question template(s), expected exactly 2." in errors, errors)
    check("valid target in the same list adds no error", len(errors) == 2, errors)
    check("templates restored after the patched check", gd.QUESTION_TEMPLATES == saved)


def test_invalid_run_leaves_project_data_alone():
    print("== Invalid targets never touch project data ==")
    before = tree_checksums(DATA)
    # Default --facts, --existing and --output: the real data files.
    code, out = run("--fact-id", "FACT999", "--fact-id", "FACT016")
    after = tree_checksums(DATA)
    check("invalid target with the real default paths -> exit 1",
          code == 1 and "Target fact validation failed" in out, out)
    check("invalid target with the real default paths -> data/ unchanged",
          diff_checksums(before, after) == ([], [], []), diff_checksums(before, after))

    d = workdir(existing="baseline")
    snapshot = tree_checksums(d)
    code, out = generate(d, "FACT016", "FACT016")
    check("invalid target -> temp inputs unchanged and no new files",
          code == 1 and diff_checksums(snapshot, tree_checksums(d)) == ([], [], []),
          diff_checksums(snapshot, tree_checksums(d)))


# ---------------------------------------------------------------------------
# Untargeted behaviour
# ---------------------------------------------------------------------------

def test_untargeted():
    print("== Untargeted run (no --fact-id) ==")
    d = workdir(existing="baseline")
    code, out = generate(d)
    drafts = rjsonl(d / "out.jsonl") if code == 0 else []
    ids = {r["example_id"] for r in drafts}
    day3 = {make_example_id(f, q) for f in DAY3_TARGETS for q in gd.QUESTION_TEMPLATES[f]}
    check("against the Stage 0 drafts -> exactly 10 new drafts",
          code == 0 and len(drafts) == 10 and "New draft examples: 10" in out
          and "Skipped (already in existing drafts): 22" in out, out)
    check("includes the FACT009 and FACT010 replacement templates",
          {i: q for i, q in REPLACEMENT_TEMPLATES.items()}
          == {r["example_id"]: r["messages"][1]["content"] for r in drafts if r["example_id"] in REPLACEMENT_TEMPLATES})
    check("the other 8 are exactly the Day 3 FACT016-FACT019 drafts", ids - set(REPLACEMENT_TEMPLATES) == day3,
          sorted(ids))
    check("the rejected FACT009/FACT010 questions are not regenerated",
          not {"FACT009-9606af01", "FACT010-a4b9ebb6"} & ids)
    check("non-verified facts are skipped and reported",
          all(f"Skipping {f}: status is 'needs_review'" in out for f in ("FACT005", "FACT013", "FACT014")), out)

    d = workdir(extra_facts=[synthetic_fact("FACT900"), synthetic_fact("FACT901", status="needs_review")])
    code, out = generate(d, extra=["--dry-run"])
    check("verified fact without templates -> warning, run still succeeds",
          code == 0 and "Warning: No question templates for FACT900" in out, out)
    check("non-verified fact without templates -> skipped, no template warning",
          "Skipping FACT901" in out and "No question templates for FACT901" not in out, out)

    # Same untargeted run, but against today's live drafts (read-only copy):
    # only templates not generated yet are new.
    d = workdir()
    shutil.copy2(DATA / "generated_drafts.jsonl", d / "existing.jsonl")
    code, out = generate(d, extra=["--dry-run"])
    live_ids = {r.get("example_id") or make_example_id(r["source_fact_id"], r["messages"][1]["content"])
                for r in rjsonl(DATA / "generated_drafts.jsonl")}
    expected_new = sum(1 for f, fact in fixture_facts().items() if fact["status"] == "verified"
                       for q in gd.QUESTION_TEMPLATES.get(f, []) if make_example_id(f, q) not in live_ids)
    check(f"against the live drafts -> new drafts = templates not yet generated ({expected_new})",
          code == 0 and f"New draft examples: {expected_new}" in out, out)


# ---------------------------------------------------------------------------

def main():
    global WORK
    data_before = tree_checksums(DATA)
    with tempfile.TemporaryDirectory(prefix="nirva_gen_") as tmp:
        WORK = tmp
        test_valid_targeting()
        test_rejected_targets()
        test_invalid_run_leaves_project_data_alone()
        test_untargeted()
    changed, added, removed = diff_checksums(data_before, tree_checksums(DATA))
    check("data/ unchanged by this test run", not (changed or added or removed), (changed, added, removed))
    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} tests passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
