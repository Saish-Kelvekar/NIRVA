"""Pre-flight tests for finetune_lora.py (dry-run only; model weights are never loaded).

Checks that the Experiment 1 config passes its pre-flight on the current
data, and that the guards refuse to run on a changed dataset, a different
base-model revision, an over-length example, an eval v2 question that has
leaked into training, or a missing mode. Nothing is written under models/
or data/.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/training/tests/test_finetune_preflight.py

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
CONFIG = ROOT / "ai" / "experiments" / "exp1" / "config.json"
PY = sys.executable

sys.dont_write_bytecode = True
sys.path.insert(0, str(TESTS))
from test_golden import diff_checksums, tree_checksums  # noqa: E402

results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name)
    if not cond and detail:
        print("     " + str(detail).encode("ascii", "backslashreplace").decode()[-1500:])


def dry_run(config_path, *extra):
    p = subprocess.run([PY, "-B", str(TRAIN / "finetune_lora.py"), "--config", str(config_path), *extra],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def variant(tmp, name, mutate):
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    mutate(cfg)
    path = Path(tmp) / f"{name}.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def main():
    data_before = tree_checksums(ROOT / "data")
    experiments = ROOT / "models" / "experiments"
    existed = experiments.exists()
    exp_before = tree_checksums(experiments) if existed else None

    print("== Experiment 1 pre-flight ==")
    code, out = dry_run(CONFIG, "--dry-run")
    check("exp1 config passes pre-flight on the current data", code == 0 and "PRE-FLIGHT PASSED" in out, out)
    check("pre-flight reports 44 examples: 36 knowledge + 8 behaviour",
          '"examples": 44' in out and '"knowledge": 36' in out and '"behaviour": 8' in out, out)
    check("pre-flight reports zero eval v2 overlaps", '"eval_v2_overlaps": 0' in out, out)

    with tempfile.TemporaryDirectory(prefix="nirva_ft_") as tmp:
        for name, mutate, expect in (
            ("changed dataset checksum", lambda c: c["data"].__setitem__("train_sha256_lf", "0" * 64), "does not match the config"),
            ("different base-model revision", lambda c: c["base_model"].__setitem__("revision", "deadbeef"), "revision"),
            ("different weights checksum", lambda c: c["base_model"].__setitem__("weights_sha256", "0" * 64), "weights checksum"),
            ("example longer than max_seq_length", lambda c: c["training"].__setitem__("max_seq_length", 100), "no truncation"),
            ("count mismatch", lambda c: c["data"].__setitem__("expected_behaviour", 7), "differ from the config"),
        ):
            code, out = dry_run(variant(tmp, name.replace(" ", "_"), mutate), "--dry-run")
            check(f"{name} -> refused, nothing trained", code == 1 and "PRE-FLIGHT FAILED" in out and expect in out, out)

        # An eval v2 question leaked into a copy of the training file must stop the run.
        leak_train = Path(tmp) / "leak_train.jsonl"
        rows = [json.loads(l) for l in (ROOT / "data" / "final_train.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        rows[0]["messages"][1]["content"] = json.loads((ROOT / "data" / "nirva_eval_v2.json").read_text(encoding="utf-8"))[8]["question"]
        leak_train.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        import hashlib
        sha = hashlib.sha256(leak_train.read_bytes().replace(b"\r\n", b"\n")).hexdigest()  # pinned form: LF

        def leak(c):
            c["data"]["train_file"] = str(leak_train)
            c["data"]["train_sha256_lf"] = sha
        code, out = dry_run(variant(tmp, "leak", leak), "--dry-run")
        check("eval v2 question present in training -> refused", code == 1 and "eval v2 overlaps training" in out, out)

    code, out = dry_run(CONFIG)
    check("no mode given -> argument error (training never starts by default)",
          code == 2 and "one of the arguments --dry-run --probe --train is required" in out, out)

    changed, added, removed = diff_checksums(data_before, tree_checksums(ROOT / "data"))
    check("data/ unchanged", not (changed or added or removed), (changed, added, removed))
    if existed:
        check("models/experiments unchanged", tree_checksums(experiments) == exp_before)
    else:
        check("no experiment output created", not experiments.exists())

    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} tests passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
