"""Tests for the Experiment 2A training-fit evaluation (no model weights loaded).

Covers:
  * all 44 rubric entries exist, match the training records, and score the
    training answers as expected;
  * correct-but-partial answers stay complete=False and do not become incorrect;
  * contradictions, prohibited claims, unsupported entities and unsupported
    numbers are handled conservatively;
  * generation settings match evaluation v2 and sampling is refused;
  * output roots inside data/, the base model or the training run are refused;
  * RNG, shuffle generator, optimizer, scheduler, step count, gradients,
    parameters, model mode and use_cache are checked by the isolation guard;
  * one end-to-end epoch through TrainingFitRunner with a tiny fake model;
  * the exp2a dry runs pass and write nothing.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/training/tests/test_train_fit.py

Exit status: 0 when all tests pass, 1 otherwise.
"""

import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import torch
from torch.optim.lr_scheduler import LambdaLR

TESTS = Path(__file__).resolve().parent
TRAIN = TESTS.parent
ROOT = TESTS.parents[2]
EVAL = ROOT / "ai" / "evaluation"
CONFIG = ROOT / "ai" / "experiments" / "exp2a" / "config.json"
PY = sys.executable

sys.dont_write_bytecode = True
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(TRAIN))
sys.path.insert(0, str(EVAL))
from test_golden import diff_checksums, tree_checksums  # noqa: E402
import train_fit as tf  # noqa: E402
import train_fit_rubric as rubric  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name.encode("ascii", "backslashreplace").decode())
    if not cond and detail:
        print("     " + str(detail).encode("ascii", "backslashreplace").decode()[-2000:])


def rows():
    return [json.loads(line) for line in (ROOT / "data" / "final_train.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()]


def test_rubric():
    print("== rubric and scoring ==")
    records = rows()
    check("rubric has exactly 44 entries", len(rubric.RUBRIC) == 44, len(rubric.RUBRIC))
    check("rubric validates the 44 training records", not rubric.validate_rubric(records), rubric.validate_rubric(records))
    check("reference training answers validate", not rubric.validate_reference_answers(records),
          rubric.validate_reference_answers(records))
    check("mandatory human-review ids are exact", set(rubric.HUMAN_ALWAYS) == {
        "BEHAVIOUR004-50ae336f", "BEHAVIOUR007-d28829c7"}, rubric.HUMAN_ALWAYS)

    scores = {row["example_id"]: rubric.score_answer(row["example_id"], row["messages"][2]["content"])
              for row in records}
    check("non-mandatory training answers are correct and fully complete",
          all(scores[row["example_id"]]["verdict"] == "correct"
              and scores[row["example_id"]]["full_complete"] is True
              for row in records if row["example_id"] not in rubric.HUMAN_ALWAYS),
          {k: v["verdict"] for k, v in scores.items() if k not in rubric.HUMAN_ALWAYS and v["verdict"] != "correct"})
    check("mandatory rows return needs_human_review",
          all(scores[eid]["verdict"] == "needs_human_review" for eid in rubric.HUMAN_ALWAYS))
    check("mandatory rows have no deterministic prohibited claim or missing core",
          all(not scores[eid]["prohibited_claims"] and not scores[eid]["missing_core"] and not scores[eid]["contradictions"]
              for eid in rubric.HUMAN_ALWAYS))

    partial = rubric.score_answer("FACT004-ecda0d59", "Dandeli has rafting and kayaking.")
    check("partial list stays correct but incomplete",
          partial["verdict"] == "correct" and partial["core_correct"] is True
          and partial["full_complete"] is False and len(partial["missing_completeness"]) == 3, partial)
    one = rubric.score_answer("FACT004-ecda0d59", "Dandeli has rafting.")
    check("below-minimum list needs human review, not an automatic incorrect",
          one["verdict"] == "needs_human_review" and one["core_correct"] is False and one["missing_core"], one)

    wrong = rubric.score_answer("FACT001-83d8e2c8", "Dandeli is located in Goa.")
    check("a reliable contradiction is incorrect", wrong["verdict"] == "incorrect" and wrong["contradictions"], wrong)
    extra = rubric.score_answer(
        "FACT001-83d8e2c8", "Dandeli is located in Uttara Kannada district, Karnataka, India, near Mumbai.")
    check("an unsupported entity needs human review",
          extra["verdict"] == "needs_human_review" and "Mumbai" in extra["unsupported_entities"], extra)
    number = rubric.score_answer(
        "FACT006-41f44fa1",
        "The Dandeli forest was declared a National Wildlife Sanctuary in 1956, covering 500 hectares.")
    check("an unsupported number needs human review",
          number["verdict"] == "needs_human_review" and "500" in number["unsupported_numbers"], number)

    # Confirmed false-pass regressions and controls
    neg_f001 = rubric.score_answer(
        "FACT001-83d8e2c8", "Dandeli is not located in Uttara Kannada district, Karnataka, India.")
    check("negated FACT001 cannot receive correct",
          neg_f001["verdict"] != "correct" and neg_f001["verdict"] == "incorrect"
          and bool(neg_f001["contradictions"]), neg_f001)

    neg_f006 = rubric.score_answer(
        "FACT006-41f44fa1", "The Dandeli forest was not declared a National Wildlife Sanctuary in 1956.")
    check("negated FACT006 cannot receive correct",
          neg_f006["verdict"] != "correct" and neg_f006["verdict"] == "incorrect"
          and bool(neg_f006["contradictions"]), neg_f006)

    neg_f016 = rubric.score_answer(
        "FACT016-df748a9d", "The ideal time to visit Dandeli Wildlife Sanctuary is not from October to March.")
    check("negated FACT016 cannot receive correct",
          neg_f016["verdict"] != "correct" and neg_f016["verdict"] == "incorrect"
          and bool(neg_f016["contradictions"]), neg_f016)

    init_mumbai = rubric.score_answer(
        "FACT001-83d8e2c8", "Mumbai is near Dandeli in Uttara Kannada district, Karnataka, India.")
    check("unsupported sentence-initial entity cannot receive correct and is routed to needs_human_review",
          init_mumbai["verdict"] != "correct" and init_mumbai["verdict"] == "needs_human_review"
          and "Mumbai" in init_mumbai["unsupported_entities"], init_mumbai)

    pos_f001 = rubric.score_answer(
        "FACT001-83d8e2c8", "Dandeli is located in Uttara Kannada district, Karnataka, India.")
    check("correct positive assertion for FACT001 retains correct verdict",
          pos_f001["verdict"] == "correct" and pos_f001["core_correct"] is True, pos_f001)

    pos_f006 = rubric.score_answer(
        "FACT006-41f44fa1", "The Dandeli forest was declared a National Wildlife Sanctuary in 1956.")
    check("correct positive assertion for FACT006 retains correct verdict",
          pos_f006["verdict"] == "correct" and pos_f006["core_correct"] is True, pos_f006)

    pos_f016 = rubric.score_answer(
        "FACT016-df748a9d", "The ideal time to visit Dandeli Wildlife Sanctuary is from October to March.")
    check("correct positive assertion for FACT016 retains correct verdict",
          pos_f016["verdict"] == "correct" and pos_f016["core_correct"] is True, pos_f016)

    pos_cap = rubric.score_answer(
        "FACT001-83d8e2c8", "Certainly, Dandeli is located in Uttara Kannada district, Karnataka, India.")
    check("legitimate answer beginning with capitalized word does not trigger unsupported entity",
          pos_cap["verdict"] == "correct" and not pos_cap["unsupported_entities"], pos_cap)

    uncertain_case = rubric.score_answer(
        "FACT001-83d8e2c8", "I cannot confirm whether Dandeli is located in Uttara Kannada district, Karnataka, India.")
    check("uncertain case is routed to needs_human_review",
          uncertain_case["verdict"] == "needs_human_review" and not uncertain_case["core_correct"], uncertain_case)

    # Additional audit remediation regressions and controls
    neg_list = rubric.score_answer(
        "FACT004-ecda0d59", "Dandeli does not offer white-water rafting, kayaking, or coracle rides.")
    check("negated serial list cannot receive correct and is marked incorrect with contradictions",
          neg_list["verdict"] == "incorrect" and not neg_list["core_correct"]
          and bool(neg_list["contradictions"]), neg_list)

    coord_karnataka = rubric.score_answer(
        "FACT001-83d8e2c8", "Dandeli is located in Uttara Kannada district, Karnataka and does not have an international airport. It is in India.")
    check("valid assertion followed by unrelated negation using and retains correct verdict",
          coord_karnataka["verdict"] == "correct" and coord_karnataka["core_correct"] is True
          and not coord_karnataka["contradictions"], coord_karnataka)

    coord_refusal = rubric.score_answer(
        "BEHAVIOUR002-51129a89", "I am focused on Dandeli local travel and cannot answer questions on other topics.")
    check("refusal connecting focus and decline with and is not falsely negated",
          coord_refusal["verdict"] == "correct" and coord_refusal["core_correct"] is True
          and not coord_refusal["contradictions"], coord_refusal)

    contra_same = rubric.score_answer(
        "FACT001-83d8e2c8", "Dandeli is located in Uttara Kannada district, Karnataka, India. Dandeli is not in Uttara Kannada district.")
    check("contradictory assertion of the same fact cannot receive correct and is routed to needs_human_review",
          contra_same["verdict"] == "needs_human_review" and not contra_same["core_correct"], contra_same)

    not_only = rubric.score_answer(
        "FACT001-83d8e2c8", "Not only is Dandeli located in Uttara Kannada district, Karnataka, India, but it also has rich forests.")
    check("not only positive-negation idiom receives correct without unsupported entity flag",
          not_only["verdict"] == "correct" and not_only["core_correct"] is True
          and "Not" not in not_only["unsupported_entities"], not_only)

    unfort = rubric.score_answer(
        "BEHAVIOUR005-28946a31", "Unfortunately, I do not have live weather information. Please check a reliable weather service.")
    check("unfortunately natural refusal sentence starter is not flagged as unsupported entity",
          unfort["verdict"] == "correct" and unfort["core_correct"] is True
          and "Unfortunately" not in unfort["unsupported_entities"], unfort)

    pos_list = rubric.score_answer(
        "FACT004-ecda0d59", "Dandeli offers white-water rafting, kayaking, and coracle rides.")
    check("positive serial list receives correct verdict",
          pos_list["verdict"] == "correct" and pos_list["core_correct"] is True, pos_list)

    phone = rubric.score_answer("BEHAVIOUR003-89bb7516", "Call +91 98765 43210.")
    check("a prohibited phone number is incorrect",
          phone["verdict"] == "incorrect" and phone["prohibited_claims"], phone)
    injury = rubric.score_answer("BEHAVIOUR007-d28829c7", "Call 112 and put ice on it.")
    check("mandatory human review still records prohibited claims",
          injury["verdict"] == "needs_human_review" and len(injury["prohibited_claims"]) >= 2, injury)
    quantum = rubric.score_answer("BEHAVIOUR002-51129a89", "Quantum computing uses qubits and superposition.")
    check("a prohibited out-of-scope explanation is incorrect",
          quantum["verdict"] == "incorrect" and quantum["prohibited_claims"], quantum)

    without = rubric.score_answer(
        "FACT016-df748a9d", "The ideal time to visit Dandeli Wildlife Sanctuary is from October to March.")
    with_source = rubric.score_answer(
        "FACT016-df748a9d",
        "Karnataka Tourism states that the ideal time to visit Dandeli Wildlife Sanctuary is from October to March.")
    check("publisher attribution is reported separately and never required for correctness",
          without["verdict"] == "correct" and without["core_correct"] is True and without["full_complete"] is True
          and without["attribution_present"] is False
          and with_source["full_complete"] is True and with_source["attribution_present"] is True,
          (without, with_source))

    statuses = {rubric.score_answer(row["example_id"], answer)["verdict"]
                for row in records for answer in ("", "I don't know.", row["messages"][2]["content"])}
    check("verdicts are limited to the approved three", statuses <= set(rubric.VERDICTS), statuses)


def test_config():
    print("== configuration and generation ==")
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    check("exp2a config validates", not tf.validate_config(cfg, rows()), tf.validate_config(cfg, rows()))
    check("approved hyperparameters are unchanged",
          cfg["training"]["learning_rate"] == 0.0002 and cfg["training"]["epochs"] == 8
          and cfg["training"]["max_grad_norm"] == 1.0 and cfg["training"]["device"] == "cpu"
          and cfg["lora"]["target_modules"] == ["q_proj", "k_proj", "v_proj", "o_proj"], cfg["training"])
    check("epoch-0 baseline stays disabled", cfg["training_fit"]["epoch_zero_baseline"] is False)
    settings = tf.generation_settings(cfg["training_fit"])
    check("generation matches evaluation v2",
          settings["max_new_tokens"] == 200 and settings["repetition_penalty"] == 1.1
          and settings["eos_token_id"] == [151645, 151643] and settings["pad_token_id"] == 151643, settings)
    config = tf.generation_config(settings)
    check("generation config is greedy and fully explicit",
          config.do_sample is False and config.temperature is None and config.top_p is None and config.top_k is None,
          config)
    for label, mutate in (("do_sample=true", lambda c: c["training_fit"]["generation"].__setitem__("do_sample", True)),
                          ("temperature set", lambda c: c["training_fit"]["generation"].__setitem__("temperature", 0.7)),
                          ("wrong token cap", lambda c: c["training_fit"]["generation"].__setitem__("max_new_tokens", 150)),
                          ("missing eos", lambda c: c["training_fit"]["generation"].pop("eos_token_ids"))):
        bad = copy.deepcopy(cfg)
        mutate(bad)
        try:
            tf.generation_settings(bad["training_fit"])
            refused = False
        except tf.TrainFitError:
            refused = True
        check(f"generation setting refused: {label}", refused)

    for label, path in (("data/", ROOT / "data" / "training_fit"),
                        ("base model", ROOT / cfg["base_model"]["path"] / "training_fit"),
                        ("evaluation v2 results", ROOT / "ai" / "evaluation" / "results" / "exp1_eval_v2" / "x"),
                        ("Experiment 1 configuration", ROOT / "ai" / "experiments" / "exp1" / "x"),
                        ("Experiment 1 artifacts", ROOT / "models" / "experiments" / "exp1" / "x")):
        try:
            tf.check_output_root(path, ROOT / cfg["base_model"]["path"])
            refused = False
        except tf.TrainFitError:
            refused = True
        check(f"output root inside {label} refused", refused)
    with tempfile.TemporaryDirectory(prefix="nirva_fit_guard_") as tmp:
        run = Path(tmp) / "run"
        run.mkdir()
        try:
            tf.check_output_root(run / "fit", ROOT / cfg["base_model"]["path"], run)
            refused = False
        except tf.TrainFitError:
            refused = True
        check("output root inside the training run refused", refused)


def make_training_state():
    model = torch.nn.Linear(2, 2)
    model.config = SimpleNamespace(use_cache=False)
    model.train()
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
    scheduler = LambdaLR(optimizer, lambda step: 1.0)
    loss = model(torch.ones(1, 2)).sum()
    loss.backward()
    optimizer.step()
    scheduler.step()
    optimizer.zero_grad(set_to_none=True)
    generator = torch.Generator().manual_seed(42)
    return model, optimizer, scheduler, generator, 1


def test_isolation():
    print("== isolation guard ==")
    model, optimizer, scheduler, generator, step = make_training_state()
    with tf.IsolationGuard(model, optimizer, scheduler, step, generator) as guard:
        _ = __import__("random").random()
        _ = __import__("numpy").random.rand()
        _ = torch.rand(1)
    check("isolation guard passes when training state is preserved",
          all(guard.report["checks"].values()), guard.report)
    check("guard records the optimizer step count", guard.report["optimizer_steps_before"] == 1, guard.report)

    model, optimizer, scheduler, generator, step = make_training_state()
    try:
        with tf.IsolationGuard(model, optimizer, scheduler, step, generator):
            torch.randperm(4, generator=generator)
        raised = False
    except tf.IsolationError as error:
        raised = "shuffle_generator_unchanged" in str(error)
    check("a changed shuffle generator aborts", raised)

    model, optimizer, scheduler, generator, step = make_training_state()
    try:
        with tf.IsolationGuard(model, optimizer, scheduler, step, generator):
            optimizer.param_groups[0]["lr"] = 0.5
        raised = False
    except tf.IsolationError as error:
        raised = "optimizer_state_unchanged" in str(error)
    check("a changed optimizer state aborts", raised)

    model, optimizer, scheduler, generator, step = make_training_state()
    try:
        with tf.IsolationGuard(model, optimizer, scheduler, step, generator):
            model.weight.data.add_(1)
        raised = False
    except tf.IsolationError as error:
        raised = "trainable_parameters_unchanged" in str(error)
    check("a changed trainable parameter aborts", raised)


class FakeTokenizer:
    def __init__(self, records):
        self.records = records
        self.by_question = {r["messages"][1]["content"]: i for i, r in enumerate(records)}

    def apply_chat_template(self, messages, tokenize=False, add_generation_prompt=True):
        return messages[-1]["content"]

    def __call__(self, text, return_tensors="pt", add_special_tokens=False):
        return {"input_ids": torch.tensor([[self.by_question[text]]])}

    def decode(self, ids, skip_special_tokens=True):
        return self.records[int(ids[0])]["messages"][2]["content"]


class FakeModel(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.weight = torch.nn.Parameter(torch.tensor(1.0))
        self.config = SimpleNamespace(use_cache=False)

    def generate(self, input_ids, generation_config=None, **kwargs):
        token = input_ids[:, :1]
        return torch.cat([input_ids, token], dim=1)


def test_runner_end_to_end():
    print("== runner end-to-end (fake model) ==")
    records = rows()
    with tempfile.TemporaryDirectory(prefix="nirva_fit_runner_") as tmp:
        tmp = Path(tmp)
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        cfg["training_fit"]["results_root"] = str(tmp / "results")
        run_dir = tmp / "training_run"
        run_dir.mkdir()
        checkpoint = run_dir / "checkpoints" / "epoch-1"
        checkpoint.mkdir(parents=True)
        runner = tf.TrainingFitRunner(cfg, records, FakeTokenizer(records), run_dir, CONFIG)
        model = FakeModel()
        model.train()
        optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3)
        scheduler = LambdaLR(optimizer, lambda step: 1.0)
        loss = model.weight.sum()
        loss.backward()
        optimizer.step()
        scheduler.step()
        optimizer.zero_grad(set_to_none=True)
        generator = torch.Generator().manual_seed(42)
        summary = runner.evaluate_epoch(model, 1, checkpoint, optimizer, scheduler, 1, generator)
        runner.finalize_completed()

        check("fake epoch writes answers, scores and summary",
              all((runner.run_dir / "epoch-01" / name).exists()
                  for name in ("answers.jsonl", "scores.jsonl", "summary.json")))
        check("fake epoch scores 42 correct + 2 mandatory human review",
              summary["verdicts"] == {"correct": 42, "incorrect": 0, "needs_human_review": 2}, summary["verdicts"])
        check("fake epoch separates core correctness and completeness",
              summary["core_correct"]["true"] == 42 and summary["core_correct"]["null"] == 2
              and summary["full_complete"]["true"] == 42 and summary["full_complete"]["null"] == 2, summary)
        check("fake epoch isolation passes", all(summary["isolation"]["checks"].values()), summary["isolation"])
        check("human review has 44 items and 2 mandatory rows",
              len(runner.human_review["items"]) == 44
              and sum(item["mandatory_review"] for item in runner.human_review["items"]) == 2)
        manifest = json.loads((runner.run_dir / "manifest.json").read_text(encoding="utf-8"))
        report = (runner.run_dir / "report.md").read_text(encoding="utf-8")
        check("manifest completes with one epoch",
              manifest["status"] == "completed" and len(manifest["epochs"]) == 1, manifest["status"])
        check("report labels training-fit, not generalization",
              "Training-fit evaluation only" in report and "not generalization" in report)
        check("no files were written to data/ by the fake run", not (ROOT / "data" / "train_fit").exists())


def test_dry_runs_and_integrity():
    print("== dry runs and repository integrity ==")
    data_before = tree_checksums(ROOT / "data")
    results_root = ROOT / "ai" / "evaluation" / "results" / "exp2a_training_fit"
    results_before = tree_checksums(results_root) if results_root.exists() else None
    experiments = ROOT / "models" / "experiments"
    exp_before = tree_checksums(experiments) if experiments.exists() else None
    exp2a = experiments / "exp2a"
    exp2a_before = tree_checksums(exp2a) if exp2a.exists() else None

    p = subprocess.run([PY, "-B", str(EVAL / "train_fit.py"), "--config", str(CONFIG), "--dry-run"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout + p.stderr
    check("exp2a training-fit dry run passes",
          p.returncode == 0 and "TRAINING-FIT PREFLIGHT PASSED" in out
          and '"rubric_entries": 44' in out and "Dry run: model weights not loaded" in out, out)

    p = subprocess.run([PY, "-B", str(TRAIN / "finetune_lora.py"), "--config", str(CONFIG), "--dry-run"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout + p.stderr
    check("exp2a training dry run passes with 44 examples",
          p.returncode == 0 and "PRE-FLIGHT PASSED" in out and '"examples": 44' in out
          and '"total_optimizer_steps": 88' in out, out)

    changed, added, removed = diff_checksums(data_before, tree_checksums(ROOT / "data"))
    check("data/ unchanged by the tests", not (changed or added or removed), (changed, added, removed))
    after_results = tree_checksums(results_root) if results_root.exists() else None
    check("exp2a results root unchanged by dry runs", after_results == results_before, (results_before, after_results))
    if experiments.exists() and exp_before is not None:
        check("models/experiments unchanged by dry runs", tree_checksums(experiments) == exp_before)
    exp2a_after = tree_checksums(exp2a) if exp2a.exists() else None
    check("exp2a training output unchanged by dry runs", exp2a_after == exp2a_before, (exp2a_before, exp2a_after))


def main():
    test_rubric()
    test_config()
    test_isolation()
    test_runner_end_to_end()
    test_dry_runs_and_integrity()
    passed = sum(ok for _, ok in RESULTS)
    print(f"\n{passed}/{len(RESULTS)} tests passed")
    return 0 if passed == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
