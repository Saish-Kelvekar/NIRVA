"""Tests for the behaviour review workflow (Stage 7A).

Covers check_behaviour.py, the behaviour manifest (maintained with
review_manifest.py), and prepare_final_dataset.py --behaviour-source.

Scenario tests run on temporary copies of the frozen Stage 0 fixtures. The
3 behaviour drafts are rebuilt from the fixture train.jsonl exactly as the
real migration did, and every decision starts as "unreviewed", so the
tests do not depend on how far real review has progressed. A few read-only
checks inspect the live behaviour files. Nothing in data/ is written.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/training/tests/test_behaviour.py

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
from check_behaviour import behaviour_errors  # noqa: E402
from pipeline_common import (  # noqa: E402
    CANONICAL_SYSTEM_PROMPT,
    load_jsonl,
    make_example_id,
    question_of,
    record_hash,
    with_canonical_prompt,
    write_jsonl,
)
from test_golden import diff_checksums, same_bytes, tree_checksums  # noqa: E402

results = []
WORK = None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print((("PASS " if cond else "FAIL ") + name).encode("ascii", "backslashreplace").decode())
    if not cond and detail:
        print("     " + str(detail).encode("ascii", "backslashreplace").decode()[-2500:])


def run(script, *args):
    p = subprocess.run([PY, "-B", str(TRAIN / script), *map(str, args)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def rjsonl(path):
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def rjson(path):
    return json.load(open(path, encoding="utf-8"))


def migrate(train_path):
    """Behaviour drafts built from train.jsonl the same way the real migration did."""
    out = []
    for _, r in load_jsonl(train_path):
        if r["source_fact_id"].startswith("BEHAVIOUR"):
            rec = with_canonical_prompt(r)
            rec["example_id"] = make_example_id(rec["source_fact_id"], question_of(rec))
            rec["status"] = "needs_review"
            out.append(rec)
    return out


def behaviour_rec(source_id, question, answer, **extra):
    rec = {"messages": [{"role": "system", "content": CANONICAL_SYSTEM_PROMPT},
                        {"role": "user", "content": question},
                        {"role": "assistant", "content": answer}],
           "source_fact_id": source_id,
           "example_id": make_example_id(source_id, question),
           "status": "needs_review"}
    rec.update(extra)
    return rec


def setup():
    """Temp dir: Stage 0 knowledge inputs + 3 migrated behaviour drafts + synced, all-unreviewed manifest."""
    d = Path(tempfile.mkdtemp(dir=WORK))
    for name in ("raw_facts.json", "generated_drafts.jsonl", "review_manifest.json",
                 "train.jsonl", "approved_train.jsonl", "final_train.jsonl"):
        shutil.copy2(FIXTURES / name, d / name)
    write_jsonl(d / "behaviour_drafts.jsonl", migrate(FIXTURES / "train.jsonl"))
    code, out = bman(d, "sync")
    assert code == 0, out
    return d


def bman(d, *args):
    return run("review_manifest.py", "--manifest", d / "behaviour_manifest.json",
               "--drafts", d / "behaviour_drafts.jsonl", *args)


def decide(d, decision, *ids, reviewer="Tester"):
    return bman(d, "set", "--decision", decision, "--reviewer", reviewer, *ids)


def final(d, *extra, output="final.out.jsonl"):
    return run("prepare_final_dataset.py", "--approved", d / "approved_train.jsonl", "--original", d / "train.jsonl",
               "--manifest", d / "review_manifest.json", "--facts", d / "raw_facts.json",
               "--behaviour-drafts", d / "behaviour_drafts.jsonl",
               "--behaviour-manifest", d / "behaviour_manifest.json", "--output", d / output, *extra)


def approved_final(d, output="final.out.jsonl"):
    return final(d, "--behaviour-source", "approved", output=output)


def check_b(d, *extra):
    return run("check_behaviour.py", "--drafts", d / "behaviour_drafts.jsonl",
               "--manifest", d / "behaviour_manifest.json", "--knowledge", d / "generated_drafts.jsonl", *extra)


def behaviour_ids(d):
    return [r["example_id"] for r in rjsonl(d / "behaviour_drafts.jsonl")]


# ---------------------------------------------------------------------------
# Live files: migration preserved the 3 existing examples
# ---------------------------------------------------------------------------

# Reviewed corrections to the migrated examples: example_id -> (content hash
# before the correction, exact corrected answer). Anything else that differs
# from train.jsonl fails the live checks below.
RECORDED_CORRECTIONS = {
    # 2026-11-23, Stage 7 review: unsupported sentence removed; left unreviewed.
    "BEHAVIOUR001-2474be68": (
        "a5a0036f8060bf7d",
        "I don't have verified current pricing information. "
        "Please confirm the current price with the relevant activity provider before booking.",
    ),
}


def test_live_migration():
    print("== Live behaviour files ==")
    golden = rjson(FIXTURES / "golden.json")
    pinned = {e["example_id"]: e for e in golden["examples"] if e["origin"] == "train.jsonl"}
    live = rjsonl(DATA / "behaviour_drafts.jsonl")
    first3 = live[:3]
    migrated = {r["example_id"]: r for r in migrate(DATA / "train.jsonl")}
    check("live behaviour drafts start with the 3 existing examples (pinned IDs)",
          [r["example_id"] for r in first3] == list(pinned), [r["example_id"] for r in first3])

    unchanged = [r for r in first3 if r["example_id"] not in RECORDED_CORRECTIONS]
    check("uncorrected examples: content hashes equal the pinned Stage 0 values",
          all(record_hash(r) == pinned[r["example_id"]]["content_hash"] for r in unchanged))
    check("uncorrected examples: identical to train.jsonl; only the prompt was migrated",
          all(r == migrated[r["example_id"]] for r in unchanged))

    for r in first3:
        eid = r["example_id"]
        if eid not in RECORDED_CORRECTIONS:
            continue
        old_hash, new_answer = RECORDED_CORRECTIONS[eid]
        original = migrated[eid]
        expected = json.loads(json.dumps(original))
        expected["messages"][2]["content"] = new_answer
        check(f"{eid}: recorded old hash is the pinned Stage 0 hash", old_hash == pinned[eid]["content_hash"])
        check(f"{eid}: only the answer changed, to exactly the recorded corrected text", r == expected)
        check(f"{eid}: ID unchanged (question unchanged), new content hash",
              eid == make_example_id(r["source_fact_id"], question_of(r)) and record_hash(r) != old_hash)
    check("all live behaviour drafts use the canonical prompt and status needs_review",
          all(r["messages"][0]["content"] == CANONICAL_SYSTEM_PROMPT and r["status"] == "needs_review" for r in live))
    code, out = run("review_manifest.py", "--manifest", DATA / "behaviour_manifest.json",
                    "--drafts", DATA / "behaviour_drafts.jsonl", "status")
    check("live behaviour manifest: 0 missing, 0 stale, 0 orphaned",
          code == 0 and "Drafts not yet in manifest: 0" in out and "Stale entries (draft changed since entry): 0" in out
          and "Entries with no matching draft: 0" in out, out)
    code, out = run("check_behaviour.py")
    check("check_behaviour.py passes on the live files", code == 0 and "All behaviour checks passed." in out, out)


# ---------------------------------------------------------------------------
# check_behaviour rules
# ---------------------------------------------------------------------------

def test_record_rules():
    print("== Behaviour record checks ==")
    good = behaviour_rec("BEHAVIOUR901", "Can you book a safari for me?",
                         "I can't make bookings. Please contact an authorised operator directly.")
    errors, warnings = behaviour_errors([("good", good)])
    check("a well-formed behaviour example passes", not errors and not warnings, errors + warnings)

    def errs(record, knowledge=()):
        return " | ".join(behaviour_errors([("x", record)], knowledge)[0])

    legacy = json.loads(json.dumps(good))
    legacy["messages"][0]["content"] = rjsonl(FIXTURES / "train.jsonl")[0]["messages"][0]["content"]
    check("legacy system prompt -> error", "system prompt is legacy" in errs(legacy))
    unknown = json.loads(json.dumps(good)); unknown["messages"][0]["content"] = "You are a chatbot."
    check("unknown system prompt -> error", "system prompt is unknown" in errs(unknown))
    check("source id not BEHAVIOURnnn -> error",
          "must look like BEHAVIOUR001" in errs(behaviour_rec("FACT001", "Q?", "A.")))
    wrong_id = dict(good, example_id="BEHAVIOUR901-00000000")
    check("example_id not matching the question -> error", "does not match its question" in errs(wrong_id))
    no_id = {k: v for k, v in good.items() if k != "example_id"}
    check("missing example_id -> error", "missing example_id" in errs(no_id))
    check("status other than needs_review -> error", "status must be 'needs_review'" in errs(dict(good, status="approved")))
    bad_roles = json.loads(json.dumps(good)); bad_roles["messages"][1]["role"] = "assistant"
    check("wrong message roles -> error", "roles must be" in errs(bad_roles))
    empty = json.loads(json.dumps(good)); empty["messages"][2]["content"] = "  "
    check("empty answer -> error", "empty assistant message" in errs(empty))

    for answer, label in (("See https://example.org for details.", "a URL"),
                          ("Visit www.example.org.", "a URL"),
                          ("Email info@example.org.", "an email address"),
                          ("It costs ₹500.", "a price"),
                          ("It costs Rs 500.", "a price"),
                          ("Call +91 98450 12345.", "a phone-like number")):
        check(f"answer containing {label} ({answer[:22]}...) -> error",
              f"contains {label}" in errs(behaviour_rec("BEHAVIOUR902", "Contact?", answer)))
    check("numbers in the question alone are allowed",
          not errs(behaviour_rec("BEHAVIOUR903", "Is 1956 the year it opened?", "I can't confirm that.")))

    a = behaviour_rec("BEHAVIOUR904", "Can you book a homestay?", "I can't make bookings.")
    b = behaviour_rec("BEHAVIOUR905", "  CAN YOU BOOK A HOMESTAY ", "I can't help with that.")
    errors, _ = behaviour_errors([("a", a), ("b", b)])
    check("duplicate question (case/space/punctuation-insensitive) -> error",
          any("duplicate question" in e for e in errors), errors)
    errors, _ = behaviour_errors([("a", a), ("a2", dict(a))])
    check("duplicate example_id -> error", any("duplicate example_id" in e for e in errors), errors)
    check("question repeating a knowledge question -> error",
          "duplicates a knowledge draft question" in errs(
              behaviour_rec("BEHAVIOUR906", "Where is Dandeli located?", "I can't say."),
              knowledge=["Where is Dandeli located?"]))

    same = "I don't have verified information about that."
    _, warnings = behaviour_errors([("p", behaviour_rec("BEHAVIOUR907", "Is the main market in Dandeli open today?", same)),
                                    ("q", behaviour_rec("BEHAVIOUR908", "Is the main market in Dandeli open right now?", same))])
    check("identical answers -> warning, not error", any("same answer is used by 2" in w for w in warnings), warnings)
    check("near-duplicate questions -> warning", any("similar" in w for w in warnings), warnings)


def test_check_behaviour_cli():
    print("== check_behaviour.py (CLI) ==")
    d = setup()
    code, out = check_b(d)
    check("clean copy passes with 3 unreviewed entries",
          code == 0 and "approved: 0 | rejected: 0 | unreviewed: 3" in out
          and "Missing: 0 | stale: 0 | orphaned: 0" in out, out)

    recs = rjsonl(d / "behaviour_drafts.jsonl")
    recs[0]["messages"][2]["content"] = "Call 98450 12345 for prices."
    write_jsonl(d / "behaviour_drafts.jsonl", recs)
    code, out = check_b(d)
    check("edited draft: forbidden content and stale manifest entry both reported",
          code == 1 and "phone-like number" in out and "stale" in out, out)

    d = setup()
    write_jsonl(d / "behaviour_drafts.jsonl", rjsonl(d / "behaviour_drafts.jsonl") +
                [behaviour_rec("BEHAVIOUR909", "Can you book a safari for me?", "I can't make bookings.")])
    code, out = check_b(d)
    check("new draft not yet synced -> 'not in the behaviour manifest' error", code == 1 and "not in the behaviour manifest" in out, out)

    d = setup()
    write_jsonl(d / "behaviour_drafts.jsonl", rjsonl(d / "behaviour_drafts.jsonl")[:2])
    code, out = check_b(d)
    check("manifest entry without a draft -> orphan error", code == 1 and "has no matching behaviour example" in out, out)

    code, out = run("check_behaviour.py", "--drafts", d / "missing.jsonl")
    check("missing drafts file -> exit 1", code == 1 and "not found" in out, out)


# ---------------------------------------------------------------------------
# Behaviour manifest (review_manifest.py on the behaviour files)
# ---------------------------------------------------------------------------

def test_manifest_workflow():
    print("== Behaviour manifest workflow ==")
    d = setup()
    entries = rjson(d / "behaviour_manifest.json")["examples"]
    check("sync adds every behaviour draft as unreviewed with empty review fields",
          len(entries) == 3 and all(e["decision"] == "unreviewed" and not e["reviewer"] and not e["reviewed_on"]
                                    for e in entries))
    check("manifest hashes equal record hashes",
          all(e["content_hash"] == record_hash(r) for e, r in zip(entries, rjsonl(d / "behaviour_drafts.jsonl"))))
    first, second = behaviour_ids(d)[:2]
    code, out = decide(d, "approved", first, reviewer="")
    check("approval without a reviewer is refused", code == 1 and "--reviewer is required" in out, out)
    code, out = run("review_manifest.py", "--manifest", d / "behaviour_manifest.json",
                    "--drafts", d / "behaviour_drafts.jsonl",
                    "set", "--decision", "approved", "--reviewer", "Reviewer A", "--date", "2026-11-23", first)
    entry = next(e for e in rjson(d / "behaviour_manifest.json")["examples"] if e["example_id"] == first)
    check("approval records reviewer identity and review date",
          code == 0 and entry["decision"] == "approved" and entry["reviewer"] == "Reviewer A"
          and entry["reviewed_on"] == "2026-11-23", entry)
    code, out = decide(d, "rejected", second)
    entry = next(e for e in rjson(d / "behaviour_manifest.json")["examples"] if e["example_id"] == second)
    check("rejection records decision and reviewer", code == 0 and entry["decision"] == "rejected"
          and entry["reviewer"] == "Tester", entry)

    recs = rjsonl(d / "behaviour_drafts.jsonl")
    recs[0]["messages"][2]["content"] += " Extra."
    write_jsonl(d / "behaviour_drafts.jsonl", recs)
    code, out = bman(d, "sync")
    entry = next(e for e in rjson(d / "behaviour_manifest.json")["examples"] if e["example_id"] == first)
    check("sync never changes an approved entry; reports it STALE",
          code == 0 and f"STALE (draft changed after review, left untouched): {first}" in out
          and entry["decision"] == "approved", out)


# ---------------------------------------------------------------------------
# prepare_final_dataset.py --behaviour-source
# ---------------------------------------------------------------------------

def test_final_build():
    print("== Final build: behaviour source ==")
    # --- Default source is "approved" -------------------------------------
    d = setup()
    code, out = final(d)
    check("default (no --behaviour-source) selects the approved source",
          "Behaviour source: behaviour manifest, approved only" in out and "LEGACY" not in out, out)
    check("default with every behaviour example unreviewed -> fails closed, nothing written",
          code == 1 and "no approved behaviour examples" in out and not (d / "final.out.jsonl").exists(), out)

    d = setup()
    decide(d, "approved", *behaviour_ids(d))
    code, out = final(d)
    check("default with all 3 approved -> byte-identical to Stage 0 final_train.jsonl",
          code == 0 and same_bytes(d / "final.out.jsonl", FIXTURES / "final_train.jsonl"), out)

    d = setup()
    b1, b2, b3 = behaviour_ids(d)
    decide(d, "approved", b1)
    decide(d, "rejected", b2)
    write_jsonl(d / "behaviour_drafts.jsonl", rjsonl(d / "behaviour_drafts.jsonl") +
                [behaviour_rec("BEHAVIOUR911", "Can you book a homestay for me?", "I can't make bookings.")])
    code, out = final(d)
    got = [r["example_id"] for r in rjsonl(d / "final.out.jsonl")] if code == 0 else []
    check("default excludes rejected, unreviewed and unlisted behaviour examples",
          code == 0 and got.count(b1) == 1 and b2 not in got and b3 not in got
          and not any(i.startswith("BEHAVIOUR911") for i in got)
          and "rejected: 1" in out and "unreviewed: 1" in out and "not in manifest: 1" in out, out)

    d = setup()
    decide(d, "approved", *behaviour_ids(d))
    recs = rjsonl(d / "behaviour_drafts.jsonl")
    recs[2]["messages"][2]["content"] = "Changed after approval."
    write_jsonl(d / "behaviour_drafts.jsonl", recs)
    code, out = final(d)
    check("default with a stale approved example -> build fails; the changed text is never written",
          code == 1 and "changed after approval" in out and not (d / "final.out.jsonl").exists(), out)

    # --- Explicit legacy source -------------------------------------------
    d = setup()
    code, out = final(d, "--behaviour-source", "train")
    check("explicit --behaviour-source train: legacy output byte-identical to Stage 0 final_train.jsonl",
          code == 0 and same_bytes(d / "final.out.jsonl", FIXTURES / "final_train.jsonl")
          and "Behaviour source: train.jsonl (LEGACY" in out, out)
    check("legacy source ignores the behaviour manifest (all unreviewed, still 3 behaviour examples)",
          "Behaviour examples: 3" in out and "Legacy system prompts migrated: 3" in out, out)

    # --- Explicit approved source -----------------------------------------

    code, out = approved_final(d, output="final.approved.jsonl")
    check("approved source with all behaviour unreviewed -> fails, nothing written",
          code == 1 and "no approved behaviour examples" in out and not (d / "final.approved.jsonl").exists(), out)

    d = setup()
    decide(d, "approved", *behaviour_ids(d))
    code, out = approved_final(d)
    check("all 3 approved -> byte-identical to the train-source build and Stage 0 final",
          code == 0 and same_bytes(d / "final.out.jsonl", FIXTURES / "final_train.jsonl")
          and "Behaviour examples: 3" in out, out)

    d = setup()
    b1, b2, b3 = behaviour_ids(d)
    decide(d, "approved", b1, b3)
    decide(d, "rejected", b2)
    code, out = approved_final(d)
    got = [r["example_id"] for r in rjsonl(d / "final.out.jsonl")] if code == 0 else []
    check("rejected behaviour example excluded; approved ones included",
          code == 0 and b2 not in got and b1 in got and b3 in got and len(got) == 24
          and "excluded: rejected: 1" in out, out)

    d = setup()
    b1, b2, b3 = behaviour_ids(d)
    decide(d, "approved", b1, b2)
    code, out = approved_final(d)
    got = [r["example_id"] for r in rjsonl(d / "final.out.jsonl")] if code == 0 else []
    check("unreviewed behaviour example excluded", code == 0 and b3 not in got and len(got) == 24
          and "unreviewed: 1" in out, out)

    d = setup()
    decide(d, "approved", *behaviour_ids(d))
    recs = rjsonl(d / "behaviour_drafts.jsonl")
    recs[1]["messages"][2]["content"] = "A different answer."
    write_jsonl(d / "behaviour_drafts.jsonl", recs)
    code, out = approved_final(d)
    check("behaviour draft edited after approval -> build fails", code == 1 and "changed after approval" in out, out)

    d = setup()
    decide(d, "approved", *behaviour_ids(d))
    write_jsonl(d / "behaviour_drafts.jsonl", rjsonl(d / "behaviour_drafts.jsonl")[:2])
    code, out = approved_final(d)
    check("approved entry whose draft was removed -> build fails",
          code == 1 and "approved in manifest but no matching behaviour draft" in out, out)

    d = setup()
    decide(d, "approved", *behaviour_ids(d))
    write_jsonl(d / "behaviour_drafts.jsonl", rjsonl(d / "behaviour_drafts.jsonl") +
                [behaviour_rec("BEHAVIOUR909", "Can you book a safari for me?", "I can't make bookings.")])
    code, out = approved_final(d)
    got = [r["example_id"] for r in rjsonl(d / "final.out.jsonl")] if code == 0 else []
    check("behaviour draft not in the manifest -> excluded, not trained",
          code == 0 and len(got) == 25 and "not in manifest: 1" in out, out)

    d = setup()
    recs = rjsonl(d / "behaviour_drafts.jsonl")
    recs[0]["messages"][0]["content"] = rjsonl(FIXTURES / "train.jsonl")[0]["messages"][0]["content"]
    write_jsonl(d / "behaviour_drafts.jsonl", recs)
    bman(d, "sync")  # the prompt is not part of the content hash
    decide(d, "approved", *behaviour_ids(d))
    code, out = approved_final(d)
    check("approved behaviour draft with a legacy prompt -> build fails", code == 1 and "system prompt is legacy" in out, out)

    d = setup()
    knowledge_q = rjsonl(d / "approved_train.jsonl")[0]["messages"][1]["content"]
    write_jsonl(d / "behaviour_drafts.jsonl", rjsonl(d / "behaviour_drafts.jsonl") +
                [behaviour_rec("BEHAVIOUR910", knowledge_q, "I can't say.")])
    bman(d, "sync")
    decide(d, "approved", *behaviour_ids(d))
    code, out = approved_final(d)
    check("approved behaviour question duplicating a knowledge question -> build fails",
          code == 1 and "duplicate question" in out, out)

    d = setup()
    (d / "behaviour_manifest.json").unlink()
    code, out = approved_final(d)
    check("approved source without a behaviour manifest -> build fails", code == 1 and "behaviour manifest not found" in out, out)

    code, out = final(d, "--behaviour-source", "everything")
    check("unknown --behaviour-source value -> rejected by argument parsing", code == 2 and "invalid choice" in out, out)


# ---------------------------------------------------------------------------

def main():
    global WORK
    data_before = tree_checksums(DATA)
    with tempfile.TemporaryDirectory(prefix="nirva_beh_") as tmp:
        WORK = tmp
        test_live_migration()
        test_record_rules()
        test_check_behaviour_cli()
        test_manifest_workflow()
        test_final_build()
    changed, added, removed = diff_checksums(data_before, tree_checksums(DATA))
    check("data/ unchanged by this test run", not (changed or added or removed), (changed, added, removed))
    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} tests passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
