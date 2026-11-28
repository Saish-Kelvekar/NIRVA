"""Training-fit evaluation for NIRVA experiments.

The runner scores the model on the 44 examples it was trained on, immediately
after each epoch checkpoint is saved. It is deliberately not generalization
evidence and it never replaces or modifies evaluation v2.

The training loop calls TrainingFitRunner.evaluate_epoch() in-process. The
runner isolates evaluation from training: RNG states, model mode, use_cache,
the shuffle generator, optimizer, scheduler, optimizer step, gradients and
trainable parameters must all be preserved or the run is aborted.
"""

import argparse
import hashlib
import json
import platform
import random
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch

PROJECT_DIR = Path(__file__).resolve().parents[2]
EVAL_DIR = Path(__file__).resolve().parent
TRAIN_DIR = PROJECT_DIR / "ai" / "training"
sys.path.insert(0, str(TRAIN_DIR))
sys.path.insert(0, str(EVAL_DIR))

import train_fit_rubric as rubric  # noqa: E402
from pipeline_common import CANONICAL_SYSTEM_PROMPT  # noqa: E402

EVALUATION_TYPE = "training_fit"
DISCLAIMER = (
    "Training-fit evaluation only. These are the 44 examples the model was trained on. "
    "Scores measure fit to training data, not generalization. Do not use them as held-out "
    "evidence or as a replacement for evaluation v2."
)
HUMAN_MANDATORY = sorted(rubric.HUMAN_ALWAYS)


class TrainFitError(Exception):
    pass


class IsolationError(TrainFitError):
    pass


def resolve(rel):
    return (PROJECT_DIR / rel).resolve()


def within(path, parent):
    return path == parent or parent in path.parents


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def display_path(path):
    path = Path(path).resolve()
    try:
        return str(path.relative_to(PROJECT_DIR))
    except ValueError:
        return str(path)


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def git_state():
    def git(*args):
        p = subprocess.run(["git", *args], cwd=PROJECT_DIR, capture_output=True, text=True)
        return p.stdout.strip() if p.returncode == 0 else None

    status = git("status", "--porcelain")
    return {"head": git("rev-parse", "HEAD"),
            "uncommitted_changes": None if status is None else len(status.splitlines())}


def build_prompt(tokenizer, question):
    messages = [{"role": "system", "content": CANONICAL_SYSTEM_PROMPT},
                {"role": "user", "content": question}]
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)


def generation_settings(fit_cfg):
    g = fit_cfg.get("generation")
    if not isinstance(g, dict):
        raise TrainFitError("training_fit.generation must be an object")
    if g.get("do_sample") is not False or g.get("num_beams") != 1:
        raise TrainFitError("training-fit generation must be greedy (do_sample=false, num_beams=1)")
    for key in ("temperature", "top_p", "top_k"):
        if key in g:
            raise TrainFitError(f"training_fit.generation.{key} is a sampling setting and is not allowed")
    try:
        settings = {"do_sample": False, "num_beams": 1,
                    "max_new_tokens": int(g["max_new_tokens"]),
                    "repetition_penalty": float(g["repetition_penalty"]),
                    "eos_token_id": [int(x) for x in g["eos_token_ids"]],
                    "pad_token_id": int(g["pad_token_id"])}
    except (KeyError, TypeError, ValueError) as error:
        raise TrainFitError(f"training_fit.generation is incomplete: {error}") from error
    expected = {"max_new_tokens": 200, "repetition_penalty": 1.1,
                "eos_token_id": [151645, 151643], "pad_token_id": 151643}
    if settings != {**settings, **expected}:
        raise TrainFitError(f"training-fit generation must match evaluation v2: {expected}")
    return settings


def generation_config(settings):
    from transformers import GenerationConfig
    return GenerationConfig(**settings, temperature=None, top_p=None, top_k=None)


FROZEN_ROOTS = (
    ("the evaluation v2 results", PROJECT_DIR / "ai" / "evaluation" / "results" / "exp1_eval_v2"),
    ("the Experiment 1 configuration", PROJECT_DIR / "ai" / "experiments" / "exp1"),
    ("the Experiment 1 artifacts", PROJECT_DIR / "models" / "experiments" / "exp1"),
)


def check_output_root(path, base_model=None, training_run=None):
    out = Path(path).resolve()
    protected = (("data/", PROJECT_DIR / "data"),
                 ("the base model", Path(base_model).resolve() if base_model else None),
                 ("the training run", Path(training_run).resolve() if training_run else None),
                 *FROZEN_ROOTS)
    for label, parent in protected:
        if parent is not None and within(out, parent):
            raise TrainFitError(f"training-fit output root {out} is inside {label}")
    if out.exists() and not out.is_dir():
        raise TrainFitError(f"training-fit output root {out} is not a directory")


def validate_config(cfg, rows, training_run=None):
    errors = []
    fit = cfg.get("training_fit")
    if not isinstance(fit, dict):
        return ["training_fit must be an object"]
    if fit.get("enabled") is not True:
        errors.append("training_fit.enabled must be true")
    if fit.get("rubric_version") != rubric.RUBRIC_VERSION:
        errors.append(f"training_fit.rubric_version must be {rubric.RUBRIC_VERSION!r}")
    if fit.get("epoch_zero_baseline") is not False:
        errors.append("training_fit.epoch_zero_baseline must be false (approved disabled)")
    if fit.get("abort_on_error") is not True:
        errors.append("training_fit.abort_on_error must be true")
    if sorted(fit.get("human_review_ids") or []) != HUMAN_MANDATORY:
        errors.append(f"training_fit.human_review_ids must be {HUMAN_MANDATORY}")
    try:
        generation_settings(fit)
    except TrainFitError as error:
        errors.append(str(error))
    try:
        check_output_root(resolve(fit["results_root"]), resolve(cfg["base_model"]["path"]), training_run)
    except (KeyError, TypeError, TrainFitError) as error:
        errors.append(f"training_fit.results_root: {error}")
    errors.extend(rubric.validate_rubric(rows))
    errors.extend(rubric.validate_reference_answers(rows))
    return errors


def _digest(value, h=None):
    h = h or hashlib.sha256()

    def update(obj):
        if isinstance(obj, dict):
            h.update(b"dict")
            for key in sorted(obj, key=str):
                update(str(key))
                update(obj[key])
        elif isinstance(obj, (list, tuple)):
            h.update(b"list")
            for item in obj:
                update(item)
        elif isinstance(obj, torch.Tensor):
            h.update(b"tensor")
            h.update(str(obj.dtype).encode())
            h.update(str(tuple(obj.shape)).encode())
            h.update(obj.detach().cpu().contiguous().numpy().tobytes())
        elif isinstance(obj, np.ndarray):
            h.update(b"array")
            h.update(str(obj.dtype).encode())
            h.update(str(obj.shape).encode())
            h.update(np.ascontiguousarray(obj).tobytes())
        else:
            h.update(repr(obj).encode("utf-8"))

    update(value)
    return h.hexdigest()


def _optimizer_steps(optimizer):
    values = []
    for state in optimizer.state.values():
        value = state.get("step")
        if isinstance(value, torch.Tensor):
            values.append(int(value.item()))
        elif isinstance(value, (int, float)):
            values.append(int(value))
    return max(values) if values else None


def _same(left, right):
    if isinstance(left, torch.Tensor) or isinstance(right, torch.Tensor):
        return torch.equal(left, right)
    if isinstance(left, np.ndarray) or isinstance(right, np.ndarray):
        return np.array_equal(left, right)
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_same(left[k], right[k]) for k in left)
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(_same(a, b) for a, b in zip(left, right))
    return left == right


class IsolationGuard:
    def __init__(self, model, optimizer, scheduler, step, generator):
        self.model = model
        self.optimizer = optimizer
        self.scheduler = scheduler
        self.step = step
        self.generator = generator
        self.python_state = random.getstate()
        self.numpy_state = np.random.get_state()
        self.torch_state = torch.get_rng_state().clone()
        self.cuda_state = ([s.clone() for s in torch.cuda.get_rng_state_all()]
                           if torch.cuda.is_available() else None)
        self.training = bool(model.training)
        self.use_cache = bool(getattr(model.config, "use_cache", False))
        self.optimizer_digest = _digest(optimizer.state_dict())
        self.optimizer_steps = _optimizer_steps(optimizer)
        self.scheduler_digest = _digest(scheduler.state_dict())
        self.generator_digest = _digest(generator.get_state())
        self.grad_digest = self._grad_digest()
        self.param_digest = self._param_digest()
        self.deterministic_algorithms = torch.are_deterministic_algorithms_enabled()
        self.deterministic_warn_only = torch.is_deterministic_algorithms_warn_only_enabled()
        self.generation_config = getattr(model, "generation_config", None)
        self.report = {}

    def _grad_digest(self):
        values = []
        for name, parameter in self.model.named_parameters():
            if parameter.requires_grad:
                values.append((name, None if parameter.grad is None else parameter.grad))
        return _digest(values)

    def _param_digest(self):
        values = []
        for name, parameter in self.model.named_parameters():
            if parameter.requires_grad:
                values.append((name, parameter))
        return _digest(values)

    def __enter__(self):
        self.model.eval()
        if hasattr(self.model.config, "use_cache"):
            self.model.config.use_cache = True
        torch.use_deterministic_algorithms(True, warn_only=True)
        return self

    def __exit__(self, exc_type, exc, tb):
        random.setstate(self.python_state)
        np.random.set_state(self.numpy_state)
        torch.set_rng_state(self.torch_state)
        if self.cuda_state is not None:
            torch.cuda.set_rng_state_all(self.cuda_state)
        if self.training:
            self.model.train()
        else:
            self.model.eval()
        if hasattr(self.model.config, "use_cache"):
            self.model.config.use_cache = self.use_cache
        torch.use_deterministic_algorithms(self.deterministic_algorithms, warn_only=self.deterministic_warn_only)
        if self.generation_config is not None:
            self.model.generation_config = self.generation_config
        elif hasattr(self.model, "generation_config"):
            delattr(self.model, "generation_config")

        checks = {
            "python_rng_restored": random.getstate() == self.python_state,
            "numpy_rng_restored": _same(np.random.get_state(), self.numpy_state),
            "torch_rng_restored": _same(torch.get_rng_state(), self.torch_state),
            "cuda_rng_restored": (self.cuda_state is None or
                                  _same(torch.cuda.get_rng_state_all(), self.cuda_state)),
            "shuffle_generator_unchanged": _digest(self.generator.get_state()) == self.generator_digest,
            "model_mode_restored": bool(self.model.training) == self.training,
            "use_cache_restored": (not hasattr(self.model.config, "use_cache")
                                   or bool(self.model.config.use_cache) == self.use_cache),
            "optimizer_state_unchanged": _digest(self.optimizer.state_dict()) == self.optimizer_digest,
            "scheduler_state_unchanged": _digest(self.scheduler.state_dict()) == self.scheduler_digest,
            "optimizer_step_unchanged": _optimizer_steps(self.optimizer) == self.optimizer_steps,
            "gradients_unchanged": self._grad_digest() == self.grad_digest,
            "trainable_parameters_unchanged": self._param_digest() == self.param_digest,
            "deterministic_algorithms_restored": (
                torch.are_deterministic_algorithms_enabled() == self.deterministic_algorithms
                and torch.is_deterministic_algorithms_warn_only_enabled() == self.deterministic_warn_only),
            "generation_config_restored": getattr(self.model, "generation_config", None) == self.generation_config,
        }
        self.report = {"checks": checks,
                       "training_mode_before": self.training,
                       "use_cache_before": self.use_cache,
                       "optimizer_step": self.step,
                       "optimizer_steps_before": self.optimizer_steps,
                       "optimizer_steps_after": _optimizer_steps(self.optimizer)}
        if not all(checks.values()):
            failed = [name for name, ok in checks.items() if not ok]
            raise IsolationError("evaluation changed training state: " + ", ".join(failed))
        return False


def summary_counts(scores):
    verdicts = Counter(score["verdict"] for score in scores)
    core = Counter("null" if score["core_correct"] is None else str(score["core_correct"]).lower()
                   for score in scores)
    complete = Counter("null" if score["full_complete"] is None else str(score["full_complete"]).lower()
                       for score in scores)
    human = [score["example_id"] for score in scores if score["human_review_required"]]
    prohibited = {score["example_id"]: score["prohibited_claims"]
                  for score in scores if score["prohibited_claims"]}
    contradictions = {score["example_id"]: score["contradictions"]
                      for score in scores if score["contradictions"]}
    missing = {score["example_id"]: score["missing_required_information"]
               for score in scores if score["missing_required_information"]}
    attribution = {"present": [score["example_id"] for score in scores if score["attribution_present"] is True],
                   "absent": [score["example_id"] for score in scores if score["attribution_present"] is False],
                   "not_applicable": [score["example_id"] for score in scores if score["attribution_present"] is None]}
    by_kind = {}
    for kind, prefix in (("knowledge", "FACT"), ("behaviour", "BEHAVIOUR")):
        subset = [score for score in scores if score["source_fact_id"].startswith(prefix)]
        by_kind[kind] = {"total": len(subset),
                         "correct": sum(score["verdict"] == "correct" for score in subset),
                         "incorrect": sum(score["verdict"] == "incorrect" for score in subset),
                         "needs_human_review": sum(score["verdict"] == "needs_human_review" for score in subset),
                         "core_correct": sum(score["core_correct"] is True for score in subset),
                         "full_complete": sum(score["full_complete"] is True for score in subset)}
    return {
        "total": len(scores),
        "verdicts": {verdict: verdicts.get(verdict, 0) for verdict in rubric.VERDICTS},
        "core_correct": {label: core.get(label, 0) for label in ("true", "false", "null")},
        "full_complete": {label: complete.get(label, 0) for label in ("true", "false", "null")},
        "human_review_required": human,
        "prohibited_claims": prohibited,
        "contradictions": contradictions,
        "missing_required_information": missing,
        "attribution": attribution,
        "by_kind": by_kind,
        "disclaimer": DISCLAIMER,
    }


class TrainingFitRunner:
    def __init__(self, cfg, rows, tokenizer, training_run, config_path):
        self.cfg = cfg
        self.rows = rows
        self.tokenizer = tokenizer
        self.training_run = Path(training_run).resolve()
        self.config_path = Path(config_path).resolve()
        self.fit = cfg["training_fit"]
        errors = validate_config(cfg, rows, self.training_run)
        if errors:
            raise TrainFitError("training-fit preflight failed: " + " | ".join(errors))
        self.settings = generation_settings(self.fit)
        self.results_root = resolve(self.fit["results_root"])
        self.results_root.mkdir(parents=True, exist_ok=True)
        self.run_dir = self.results_root / ("run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
        try:
            self.run_dir.mkdir(parents=True, exist_ok=False)
        except FileExistsError as error:
            raise TrainFitError(f"training-fit result directory already exists: {self.run_dir}") from error
        self.started = datetime.now(timezone.utc).isoformat()
        self.scores_by_epoch = []
        self.manifest = {
            "experiment": cfg.get("experiment"),
            "evaluation_type": EVALUATION_TYPE,
            "disclaimer": DISCLAIMER,
            "status": "running",
            "started_utc": self.started,
            "config_file": str(self.config_path),
            "training_run": display_path(self.training_run),
            "base_model": cfg["base_model"],
            "data": {"train_file": cfg["data"]["train_file"],
                     "train_sha256_lf": cfg["data"]["train_sha256_lf"],
                     "examples": len(rows)},
            "generation": self.settings,
            "rubric": {"version": rubric.RUBRIC_VERSION,
                       "entries": len(rubric.RUBRIC),
                       "sha256": sha256_text(json.dumps(rubric.RUBRIC, sort_keys=True))},
            "human_review_mandatory": HUMAN_MANDATORY,
            "versions": {"python": sys.version.split()[0], "torch": torch.__version__,
                         "numpy": np.__version__, "transformers": __import__("transformers").__version__},
            "hardware": {"platform": platform.platform(), "processor": platform.processor(),
                         "torch_threads": torch.get_num_threads()},
            "git": git_state(),
            "epochs": [],
        }
        self.human_review = {
            "evaluation_type": EVALUATION_TYPE,
            "disclaimer": DISCLAIMER,
            "instructions": ("Review each item against its training answer. Automated verdicts are "
                             "conservative; needs_human_review means the deterministic rubric could not resolve it."),
            "reviewer": None, "reviewed_on": None,
            "items": [{"example_id": row["example_id"], "source_fact_id": row["source_fact_id"],
                       "question": row["messages"][1]["content"],
                       "reference_answer": row["messages"][2]["content"],
                       "mandatory_review": row["example_id"] in HUMAN_MANDATORY,
                       "epochs": []} for row in rows],
        }
        self._write_static()
        self._write_manifest()
        self._write_human_review()
        self._write_report()

    def _write_static(self):
        write_json(self.run_dir / "rubric.json",
                   {"version": rubric.RUBRIC_VERSION, "evaluation_type": EVALUATION_TYPE,
                    "disclaimer": DISCLAIMER, "entries": rubric.RUBRIC})

    def _write_manifest(self):
        write_json(self.run_dir / "manifest.json", self.manifest)

    def _write_human_review(self):
        write_json(self.run_dir / "human_review.json", self.human_review)

    def _write_report(self):
        (self.run_dir / "report.md").write_text(self.render_report(), encoding="utf-8")

    def evaluate_epoch(self, model, epoch, checkpoint, optimizer, scheduler, step, generator):
        start = time.perf_counter()
        checkpoint = Path(checkpoint).resolve()
        guard = IsolationGuard(model, optimizer, scheduler, step, generator)
        try:
            with guard:
                model.eval()
                gen_config = generation_config(self.settings)
                model.generation_config = gen_config
                answers, scores = [], []
                for row in self.rows:
                    prompt = build_prompt(self.tokenizer, row["messages"][1]["content"])
                    inputs = self.tokenizer(prompt, return_tensors="pt", add_special_tokens=False)
                    t0 = time.perf_counter()
                    with torch.inference_mode():
                        output = model.generate(**inputs)
                    seconds = time.perf_counter() - t0
                    new = output[0][inputs["input_ids"].shape[1]:].tolist()
                    answer = self.tokenizer.decode(new, skip_special_tokens=True)
                    hit_max = len(new) >= self.settings["max_new_tokens"]
                    answer_row = {
                        "example_id": row["example_id"], "source_fact_id": row["source_fact_id"],
                        "question": row["messages"][1]["content"],
                        "reference_answer": row["messages"][2]["content"],
                        "answer": answer, "generated_tokens": len(new),
                        "stopped_at_eos": bool(new) and new[-1] in self.settings["eos_token_id"],
                        "hit_max_new_tokens": hit_max,
                        "prompt_tokens": int(inputs["input_ids"].shape[1]),
                        "seconds": round(seconds, 3),
                    }
                    score = rubric.score_answer(row["example_id"], answer, hit_max_new_tokens=hit_max)
                    answers.append(answer_row)
                    scores.append({**answer_row, **score})
        except Exception as error:
            if isinstance(error, IsolationError):
                raise
            raise TrainFitError(f"training-fit evaluation failed for epoch {epoch}: {error}") from error

        generation_seconds = round(time.perf_counter() - start, 1)
        epoch_dir = self.run_dir / f"epoch-{epoch:02d}"
        epoch_dir.mkdir(parents=True, exist_ok=False)
        write_jsonl(epoch_dir / "answers.jsonl", answers)
        write_jsonl(epoch_dir / "scores.jsonl", scores)
        summary = summary_counts(scores)
        summary.update({"epoch": epoch, "checkpoint": display_path(checkpoint),
                        "evaluation_type": EVALUATION_TYPE, "isolation": guard.report,
                        "timings": {"generation_seconds": generation_seconds, "total_seconds": round(
                            time.perf_counter() - start, 1)}})
        write_json(epoch_dir / "summary.json", summary)

        self.scores_by_epoch.append((epoch, scores))
        for item in self.human_review["items"]:
            score = next(score for score in scores if score["example_id"] == item["example_id"])
            item["epochs"].append({
                "epoch": epoch, "automated_verdict": score["verdict"],
                "core_correct": score["core_correct"], "full_complete": score["full_complete"],
                "missing_required_information": score["missing_required_information"],
                "prohibited_claims": score["prohibited_claims"],
                "contradictions": score["contradictions"],
                "human_review_required": score["human_review_required"],
                "human_review_reasons": score["human_review_reasons"],
                "reviewer_verdict": None, "reviewer_notes": "",
            })
        self.manifest["epochs"].append({
            "epoch": epoch, "checkpoint": summary["checkpoint"],
            "answers_sha256": sha256_file(epoch_dir / "answers.jsonl"),
            "scores_sha256": sha256_file(epoch_dir / "scores.jsonl"),
            "summary": summary, "isolation": guard.report,
        })
        self._write_manifest()
        self._write_human_review()
        self._write_report()
        return summary

    def finalize_completed(self):
        self.manifest.update(status="completed", finished_utc=datetime.now(timezone.utc).isoformat(),
                             total_seconds=round(sum(
                                 e["summary"]["timings"]["total_seconds"] for e in self.manifest["epochs"]), 1))
        self._write_manifest()
        self._write_report()

    def record_failure(self, error, epoch=None, checkpoint=None):
        self.manifest.update(status="failed", finished_utc=datetime.now(timezone.utc).isoformat(),
                             failure={"epoch": epoch,
                                      "checkpoint": display_path(checkpoint) if checkpoint else None,
                                      "error": str(error)})
        self._write_manifest()
        self._write_report()

    def render_report(self):
        m = self.manifest
        lines = ["# NIRVA Experiment 2A: training-fit evaluation", "",
                 f"> **{DISCLAIMER}**", "",
                 f"Generated by `ai/evaluation/train_fit.py`. Status: **{m['status']}**.", "",
                 "## Run details", "", "| | |", "|---|---|",
                 f"| Experiment | `{m['experiment']}` |",
                 f"| Training run | `{m['training_run']}` |",
                 f"| Training examples | {m['data']['examples']} |",
                 f"| Rubric | `{m['rubric']['version']}` ({m['rubric']['entries']} entries) |",
                 f"| Decoding | {', '.join(f'{k}={v}' for k, v in m['generation'].items())} |",
                 f"| Results | `{display_path(self.run_dir)}` |", ""]
        if m["epochs"]:
            lines += ["## Epoch summary", "",
                      "| Epoch | Correct | Incorrect | Needs human review | Core correct | Full complete | Human review |",
                      "|---|---|---|---|---|---|---|"]
            for entry in m["epochs"]:
                s = entry["summary"]
                lines.append(f"| {entry['epoch']} | {s['verdicts']['correct']} | {s['verdicts']['incorrect']} | "
                             f"{s['verdicts']['needs_human_review']} | {s['core_correct']['true']} | "
                             f"{s['full_complete']['true']} | {len(s['human_review_required'])} |")
            lines += ["", "Core correctness and full-answer completeness are reported separately. "
                      "A correct but partial answer is not counted as fully complete.", ""]
        if m.get("failure"):
            lines += ["## Failure", "", f"- Epoch: {m['failure']['epoch']}",
                      f"- Checkpoint preserved: `{m['failure']['checkpoint']}`",
                      f"- Error: `{m['failure']['error']}`", ""]
        latest = self.scores_by_epoch[-1][1] if self.scores_by_epoch else []
        pending = [s for s in latest if s["verdict"] != "correct" or not s["full_complete"]
                   or s["human_review_required"]]
        if pending:
            lines += ["## Items needing attention (latest epoch)", "",
                      "| Example | Verdict | Core | Complete | Missing / prohibited / reason |",
                      "|---|---|---|---|---|"]
            for s in pending:
                detail = []
                if s["missing_required_information"]:
                    detail.append("missing: " + "; ".join(s["missing_required_information"]))
                if s["prohibited_claims"]:
                    detail.append("prohibited: " + "; ".join(s["prohibited_claims"]))
                if s["contradictions"]:
                    detail.append("contradiction: " + "; ".join(s["contradictions"]))
                if s["human_review_reasons"] and not detail:
                    detail.append("; ".join(s["human_review_reasons"]))
                if s["unsupported_entities"]:
                    detail.append("unsupported entities: " + ", ".join(s["unsupported_entities"]))
                if s["unsupported_numbers"]:
                    detail.append("unsupported numbers: " + ", ".join(s["unsupported_numbers"]))
                core = "n/a" if s["core_correct"] is None else str(s["core_correct"]).lower()
                complete = "n/a" if s["full_complete"] is None else str(s["full_complete"]).lower()
                lines.append(f"| `{s['example_id']}` | {s['verdict']} | {core} | {complete} | "
                             f"{' ; '.join(detail).replace('|', '/')} |")
            lines.append("")
        lines += ["## Isolation", "",
                  "Every epoch evaluation requires these checks to pass; otherwise training aborts after "
                  "the completed checkpoint is preserved.", ""]
        if m["epochs"]:
            checks = m["epochs"][-1]["isolation"]["checks"]
            for name, ok in checks.items():
                lines.append(f"- `{name}`: {'PASS' if ok else 'FAIL'}")
            lines.append("")
        lines += ["## Human review", "",
                  f"Mandatory human review: {', '.join(f'`{x}`' for x in HUMAN_MANDATORY)}.", "",
                  "Use `human_review.json` for reviewer verdicts and notes. Automated verdicts are not a "
                  "substitute for human judgement.", ""]
        return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description="NIRVA training-fit evaluation.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true", help="validate config and rubric; load no model")
    args = parser.parse_args(argv)
    config_path = args.config.resolve()
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    rows = load_jsonl(resolve(cfg["data"]["train_file"]))
    errors = validate_config(cfg, rows)
    if errors:
        print("TRAINING-FIT PREFLIGHT FAILED: " + " | ".join(errors))
        return 1
    print("TRAINING-FIT PREFLIGHT PASSED")
    print(json.dumps({"experiment": cfg.get("experiment"), "examples": len(rows),
                      "rubric_entries": len(rubric.RUBRIC),
                      "mandatory_human_review": HUMAN_MANDATORY,
                      "generation": generation_settings(cfg["training_fit"])}, indent=2))
    if args.dry_run:
        print("Dry run: model weights not loaded; nothing written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
