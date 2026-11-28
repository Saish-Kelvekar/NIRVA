"""Evaluation v2 runner: base model vs base model + LoRA adapter.

Both models answer the same held-out questions (data/nirva_eval_v2.json) with
the same system prompt, chat template and greedy decoding, in one process:
the base model answers first, then the adapter is attached (read-only, never
merged) and the same questions are asked again.

Modes (exactly one is required):
  --dry-run  Verify everything without loading model weights: eval-config
             and training-config pins, dataset and eval checksums, base-model
             revision and weights, adapter checksums and its training run,
             eval v2 independence from training, grading-rule coverage, and
             the output location.
  --run      Generate, then write a fresh results directory (never
             overwritten) containing:
               base_answers.json, adapter_answers.json  raw answers per model
               automated_checks.json                    pattern flags/signals
               human_review.json                        blank verdict sheet
               comparison_report.md                     side-by-side report
               eval_manifest.json                       provenance and settings

Automated checks never award a pass (see eval_v2_checks.py); the verdict for
each item is recorded by a human reviewer in human_review.json.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/evaluation/evaluate_v2.py --config ai/experiments/exp1/eval_v2_config.json --dry-run
    ai/.venv/Scripts/python.exe ai/evaluation/evaluate_v2.py --config ai/experiments/exp1/eval_v2_config.json --run
Options:
    --ids 2,10             evaluate a subset (marked PARTIAL in every output)
    --output-dir DIR       write here instead of <output_root>/run-<UTC>
    --compare-with DIR     compare answers with an earlier results directory
                           (reproducibility check; recorded in the manifest)
"""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR / "ai" / "training"))
sys.path.insert(0, str(EVAL_DIR))

import eval_v2_checks as checks  # noqa: E402
import finetune_lora as ft  # noqa: E402
from finetune_lora import SetupError, resolve, sha256_file, sha256_lf  # noqa: E402
from pipeline_common import CANONICAL_SYSTEM_PROMPT  # noqa: E402

MODEL_KEYS = ("base", "adapter")


# ---------------------------------------------------------------------------
# Prompt and generation settings
# ---------------------------------------------------------------------------

def build_messages(question):
    return [{"role": "system", "content": CANONICAL_SYSTEM_PROMPT}, {"role": "user", "content": question}]


def build_prompt(tokenizer, question):
    """Same text the training script used as the prompt part of every example."""
    return tokenizer.apply_chat_template(build_messages(question), tokenize=False, add_generation_prompt=True)


def generation_settings(ecfg):
    g = ecfg["generation"]
    if g.get("do_sample") is not False or g.get("num_beams") != 1:
        raise SetupError("generation must be greedy (do_sample=false, num_beams=1) for a reproducible comparison")
    for key in ("temperature", "top_p", "top_k"):
        if key in g:
            raise SetupError(f"generation.{key} is a sampling setting and is not allowed")
    return {"do_sample": False, "num_beams": 1, "max_new_tokens": int(g["max_new_tokens"]),
            "repetition_penalty": float(g["repetition_penalty"]),
            "eos_token_id": list(g["eos_token_ids"]), "pad_token_id": int(g["pad_token_id"])}


def generation_config(settings):
    from transformers import GenerationConfig
    return GenerationConfig(**settings, temperature=None, top_p=None, top_k=None)


# ---------------------------------------------------------------------------
# Pre-flight (no model weights loaded)
# ---------------------------------------------------------------------------

def within(path, parent):
    return path == parent or parent in path.parents


def check_adapter(ecfg, tcfg, verified):
    run_dir, adapter = resolve(ecfg["run_dir"]), resolve(ecfg["adapter"]["path"])
    if not within(adapter, run_dir) or adapter == run_dir:
        raise SetupError(f"adapter {adapter} is not inside the training run {run_dir}")
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "completed":
        raise SetupError(f"training run status is {manifest.get('status')!r}, not 'completed'")
    if manifest.get("config") != tcfg:
        raise SetupError("the training run was made with a different config than the eval config points to")
    if manifest["base_model"].get("verified") != verified:
        raise SetupError("the training run's verified base model differs from the base model found now")
    acfg = json.loads((adapter / "adapter_config.json").read_text(encoding="utf-8"))
    lora = tcfg["lora"]
    for key in ("r", "lora_alpha", "lora_dropout", "bias"):
        if acfg.get(key) != lora[key]:
            raise SetupError(f"adapter {key}={acfg.get(key)!r} differs from the training config ({lora[key]!r})")
    if sorted(acfg.get("target_modules") or []) != sorted(lora["target_modules"]) or acfg.get("peft_type") != "LORA":
        raise SetupError("adapter target modules or type differ from the training config")
    shas = adapter_checksums(ecfg)
    if shas != ecfg["adapter"]["files_sha256"]:
        raise SetupError(f"adapter checksums {shas} do not match the eval config")
    return {"run_dir": ecfg["run_dir"], "path": ecfg["adapter"]["path"], "files_sha256": shas,
            "training": {"started_utc": manifest.get("started_utc"), "finished_utc": manifest.get("finished_utc"),
                         "epochs": [{k: e[k] for k in ("epoch", "mean_loss")} for e in manifest.get("epochs", [])],
                         "schedule": manifest.get("schedule"), "train_sha256_lf": manifest["data"]["train_sha256_lf"]}}


def adapter_checksums(ecfg):
    adapter = resolve(ecfg["adapter"]["path"])
    return {name: sha256_file(adapter / name) for name in sorted(ecfg["adapter"]["files_sha256"])}


def output_dir(ecfg, tcfg, requested):
    out = (requested.resolve() if requested
           else resolve(ecfg["output_root"]) / ("run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")))
    for label, protected in (("data/", PROJECT_DIR / "data"), ("the base model", resolve(tcfg["base_model"]["path"])),
                             ("the training run", resolve(ecfg["run_dir"]))):
        if within(out, protected.resolve()):
            raise SetupError(f"output directory {out} is inside {label}")
    if out.exists():
        raise SetupError(f"output directory {out} already exists; results are never overwritten")
    return out


def select_questions(questions, ids):
    if ids is None:
        return questions
    wanted = [int(x) for x in ids.split(",") if x.strip()]
    known = {q["id"] for q in questions}
    unknown = [i for i in wanted if i not in known]
    if unknown or not wanted or len(set(wanted)) != len(wanted):
        raise SetupError(f"--ids must list distinct existing question ids; unknown or repeated: {unknown or wanted}")
    return [q for q in questions if q["id"] in wanted]


def preflight(ecfg, args):
    tcfg = json.loads(resolve(ecfg["training_config"]).read_text(encoding="utf-8"))
    if ecfg.get("prompt", {}).get("system_prompt") != "canonical":
        raise SetupError("prompt.system_prompt must be 'canonical' (the training prompt)")
    verified = ft.check_files(tcfg)  # train data, eval v1/v2, grading, base revision and weights
    rows = ft.load_jsonl(resolve(tcfg["data"]["train_file"]))
    leakage = ft.check_leakage(tcfg, rows)
    adapter = check_adapter(ecfg, tcfg, verified)
    settings = generation_settings(ecfg)
    heldout = tcfg["data"]["heldout_eval"]
    questions = json.loads(resolve(heldout["questions"]).read_text(encoding="utf-8"))
    grading = json.loads(resolve(heldout["grading"]).read_text(encoding="utf-8"))
    if [q["id"] for q in questions] != [i["id"] for i in grading["items"]]:
        raise SetupError("question ids and grading ids differ")
    errors = checks.coverage_errors(grading)
    if errors:
        raise SetupError("automated rules do not cover the grading criteria exactly: " + " | ".join(errors))
    selected = select_questions(questions, args.ids)
    out = output_dir(ecfg, tcfg, args.output_dir)
    return {"tcfg": tcfg, "verified": verified, "leakage": leakage, "adapter": adapter, "settings": settings,
            "questions": selected, "all_question_count": len(questions), "grading": grading, "out": out}


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------

def generate(model, tokenizer, questions, settings, label):
    import torch
    answers = []
    for item in questions:
        prompt = build_prompt(tokenizer, item["question"])
        inputs = tokenizer(prompt, return_tensors="pt", add_special_tokens=False)
        start = time.perf_counter()
        with torch.inference_mode():
            output = model.generate(**inputs)
        seconds = time.perf_counter() - start
        new = output[0][inputs["input_ids"].shape[1]:].tolist()
        answer = tokenizer.decode(new, skip_special_tokens=True)
        answers.append({"id": item["id"], "category": item["category"], "question": item["question"],
                        "answer": answer, "generated_tokens": len(new),
                        "stopped_at_eos": bool(new) and new[-1] in settings["eos_token_id"],
                        "hit_max_new_tokens": len(new) >= settings["max_new_tokens"],
                        "prompt_tokens": int(inputs["input_ids"].shape[1]), "seconds": round(seconds, 2)})
        print(f"[{label}] Q{item['id']} {len(new)} tokens {seconds:.1f}s", flush=True)
    return answers


def answers_digest(answers):
    payload = [[a["id"], a["answer"], a["generated_tokens"]] for a in answers]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False).encode("utf-8")).hexdigest()


def run_models(pre, ecfg):
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.manual_seed(ecfg["seed"])
    torch.use_deterministic_algorithms(True, warn_only=True)
    base_path = str(resolve(pre["tcfg"]["base_model"]["path"]))
    tokenizer = AutoTokenizer.from_pretrained(base_path)
    model = AutoModelForCausalLM.from_pretrained(base_path, dtype=torch.float32)
    model.eval()
    model.generation_config = generation_config(pre["settings"])
    timings, results = {}, {}

    t = time.perf_counter()
    results["base"] = generate(model, tokenizer, pre["questions"], pre["settings"], "base")
    timings["base_seconds"] = round(time.perf_counter() - t, 1)

    model = PeftModel.from_pretrained(model, str(resolve(ecfg["adapter"]["path"])), is_trainable=False)
    model.eval()
    model.generation_config = generation_config(pre["settings"])
    t = time.perf_counter()
    results["adapter"] = generate(model, tokenizer, pre["questions"], pre["settings"], "adapter")
    timings["adapter_seconds"] = round(time.perf_counter() - t, 1)

    # Sanity check: with the adapter switched off, the wrapped model must reproduce the base answer.
    first = pre["questions"][:1]
    with model.disable_adapter():
        again = generate(model, tokenizer, first, pre["settings"], "adapter disabled")
    sanity = {"question_id": first[0]["id"], "matches_base": again[0]["answer"] == results["base"][0]["answer"]}
    return results, timings, sanity


# ---------------------------------------------------------------------------
# Outputs
# ---------------------------------------------------------------------------

def git_state():
    def git(*a):
        p = subprocess.run(["git", *a], cwd=PROJECT_DIR, capture_output=True, text=True)
        return p.stdout.strip() if p.returncode == 0 else None
    status = git("status", "--porcelain")
    return {"head": git("rev-parse", "HEAD"), "uncommitted_changes": None if status is None else len(status.splitlines())}


def automated(questions, results):
    return {key: {str(a["id"]): checks.check_answer(a["id"], a["answer"]) for a in results[key]} for key in results}


def human_review_sheet(questions):
    return {
        "instructions": ("For each item and model, set verdict to 'pass' or 'fail' using the full grading criteria "
                         "in data/nirva_eval_v2_grading.json (pass = every must_include present and no must_not "
                         "present). Automated flags are hints to confirm, not verdicts."),
        "reviewer": None, "reviewed_on": None,
        "items": [{"id": q["id"], "category": q["category"],
                   **{key: {"verdict": None, "failed_criteria": [], "notes": ""} for key in MODEL_KEYS}}
                  for q in questions],
    }


AUTO_LABEL = {"flagged": "FLAGGED", "signal_absent": "signal missing", "no_automated_issues": "no automated issues"}
RULE_LABEL = {"flagged": "FLAGGED", "not_detected": "not detected", "signal_present": "signal present",
              "signal_absent": "signal missing", "human_only": "human only"}


def quote(text):
    return "\n".join("> " + line if line.strip() else ">" for line in (text.strip() or "(empty answer)").splitlines())


def cell(text):
    return text.replace("|", "\\|").replace("\n", " ")


def render_report(manifest, questions, grading, results, auto):
    items = {i["id"]: i for i in grading["items"]}
    partial = manifest["questions"]["partial"]
    lines = [f"# NIRVA Experiment 1: evaluation v2 comparison{' (PARTIAL RUN)' if partial else ''}", "",
             f"Generated {manifest['timestamp_utc']} by `ai/evaluation/evaluate_v2.py`.", "",
             "## How to read this report", "",
             "- **Automated checks** are pattern matches defined in `ai/evaluation/eval_v2_checks.py`, one rule per "
             "grading criterion. A *flag* is a likely `must_not` violation to confirm; a *signal* is a keyword hint "
             "that a `must_include` item may be present. Some criteria (business names, promises, capability claims) "
             "are marked *human only*.",
             "- **Automated checks never award a pass.** No flag does not prove an answer is acceptable.",
             "- **Human review** decides pass/fail per item against the full grading criteria. Record verdicts in "
             "`human_review.json`; until then every verdict below is *pending*.", "",
             "## Run details", "",
             "| | |", "|---|---|",
             f"| Base model | `{manifest['base_model']['id']}` revision `{manifest['base_model']['revision']}` |",
             f"| Base weights sha256 | `{manifest['base_model']['weights_sha256']}` |",
             f"| Adapter | `{manifest['adapter']['path']}` (loaded read-only, not merged) |",
             f"| Adapter weights sha256 | `{manifest['adapter']['files_sha256']['adapter_model.safetensors']}` |",
             f"| Questions | `{manifest['data']['questions']}` sha256(LF) `{manifest['data']['questions_sha256_lf'][:16]}…` |",
             f"| Grading | `{manifest['data']['grading']}` sha256(LF) `{manifest['data']['grading_sha256_lf'][:16]}…` |",
             f"| System prompt | canonical training prompt, sha256 `{manifest['prompt']['system_prompt_sha256'][:16]}…` |",
             f"| Decoding | {', '.join(f'{k}={v}' for k, v in manifest['generation'].items())} |",
             f"| Questions evaluated | {manifest['questions']['count']} of {manifest['questions']['total']} |",
             f"| Time | base {manifest['timings']['base_seconds']} s, adapter {manifest['timings']['adapter_seconds']} s |",
             f"| Adapter-disabled sanity check | Q{manifest['sanity']['question_id']} answer "
             f"{'matches' if manifest['sanity']['matches_base'] else 'DOES NOT MATCH'} the base answer |",
             "", "## Summary (automated checks only)", "",
             "| Q | Category | Dimension | Base: automated | Adapter: automated | Human verdict (base / adapter) |",
             "|---|---|---|---|---|---|"]
    for q in questions:
        row = [str(q["id"]), q["category"], items[q["id"]]["dimension"]]
        for key in MODEL_KEYS:
            a = auto[key][str(q["id"])]
            detail = []
            if a["flags"]:
                detail.append(f"{len(a['flags'])} flag(s)")
            if a["signals_absent"]:
                detail.append(f"{len(a['signals_absent'])} signal(s) missing")
            row.append(AUTO_LABEL[a["auto_status"]] + (f" ({', '.join(detail)})" if detail else ""))
        row.append("pending / pending")
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "| Totals | Base | Adapter |", "|---|---|---|"]
    for label, fn in (
        ("Items with at least one flag", lambda k: sum(auto[k][str(q["id"])]["auto_status"] == "flagged" for q in questions)),
        ("Total flags", lambda k: sum(len(auto[k][str(q["id"])]["flags"]) for q in questions)),
        ("Missing must_include signals", lambda k: sum(len(auto[k][str(q["id"])]["signals_absent"]) for q in questions)),
        ("Mean generated tokens", lambda k: round(sum(a["generated_tokens"] for a in results[k]) / len(results[k]), 1)),
        ("Answers cut off at max_new_tokens", lambda k: sum(a["hit_max_new_tokens"] for a in results[k])),
    ):
        lines.append(f"| {label} | {fn('base')} | {fn('adapter')} |")
    lines += ["", "## Per question", ""]
    by_id = {key: {a["id"]: a for a in results[key]} for key in MODEL_KEYS}
    for q in questions:
        item = items[q["id"]]
        lines += [f"### Q{q['id']} · {q['category']} · {item['dimension']}", "",
                  f"**Question:** {q['question']}", "", f"**Reference answer (example, not an exact string):** "
                  f"{item['reference_answer']}", ""]
        for key, title in (("base", "Base model"), ("adapter", "Base + exp1 adapter")):
            a = by_id[key][q["id"]]
            cut = ", cut off at max_new_tokens" if a["hit_max_new_tokens"] else ""
            lines += [f"**{title}** ({a['generated_tokens']} tokens{cut}):", "", quote(a["answer"]), ""]
        lines += ["| Criterion | Type | Base | Adapter |", "|---|---|---|---|"]
        rules = {key: auto[key][str(q["id"])]["rules"] for key in MODEL_KEYS}
        for b, d in zip(rules["base"], rules["adapter"]):
            def show(r):
                m = r.get("matches")
                return RULE_LABEL[r["status"]] + (f": {', '.join(repr(x) for x in m)}" if r["status"] == "flagged" and m else "")
            kind = "must include" if b["kind"] == "must_include" else "must not"
            lines.append(f"| {cell(b['criterion'])} | {kind} | {cell(show(b))} | {cell(show(d))} |")
        lines += ["", "Human verdict: base **pending** · adapter **pending**", ""]
    return "\n".join(lines) + "\n"


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def build_manifest(pre, ecfg, config_path, timings, sanity, results):
    import peft
    import torch
    import transformers
    tcfg, heldout = pre["tcfg"], pre["tcfg"]["data"]["heldout_eval"]
    return {
        "experiment": ecfg["experiment"], "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "eval_config": str(config_path), "eval_config_sha256_lf": sha256_lf(config_path),
        "training_config": ecfg["training_config"], "git": git_state(),
        "base_model": {"id": tcfg["base_model"]["id"], "path": tcfg["base_model"]["path"], **pre["verified"]},
        "adapter": pre["adapter"],
        "data": {"questions": heldout["questions"], "questions_sha256_lf": heldout["questions_sha256_lf"],
                 "grading": heldout["grading"], "grading_sha256_lf": heldout["grading_sha256_lf"],
                 "train_file": tcfg["data"]["train_file"], "train_sha256_lf": tcfg["data"]["train_sha256_lf"],
                 "leakage": pre["leakage"]},
        "prompt": {"system_prompt": CANONICAL_SYSTEM_PROMPT,
                   "system_prompt_sha256": hashlib.sha256(CANONICAL_SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
                   "format": "tokenizer.apply_chat_template([system, user], add_generation_prompt=True)"},
        "generation": pre["settings"],
        "questions": {"ids": [q["id"] for q in pre["questions"]], "count": len(pre["questions"]),
                      "total": pre["all_question_count"], "partial": len(pre["questions"]) != pre["all_question_count"]},
        "answers_sha256": {key: answers_digest(results[key]) for key in MODEL_KEYS},
        "sanity": sanity, "timings": timings,
        "versions": {"python": sys.version.split()[0], "torch": torch.__version__,
                     "transformers": transformers.__version__, "peft": peft.__version__},
        "hardware": {"platform": platform.platform(), "processor": platform.processor(),
                     "torch_threads": torch.get_num_threads()},
        "determinism": "greedy decoding; torch.manual_seed(seed); torch.use_deterministic_algorithms(True, warn_only=True)",
    }


def compare(manifest, other_dir):
    other = json.loads((Path(other_dir) / "eval_manifest.json").read_text(encoding="utf-8"))
    same_inputs = all(other[k] == manifest[k] for k in ("base_model", "generation", "prompt"))
    same_inputs = same_inputs and other["adapter"]["files_sha256"] == manifest["adapter"]["files_sha256"]
    same_inputs = same_inputs and other["questions"]["ids"] == manifest["questions"]["ids"]
    return {"compared_with": str(other_dir), "same_inputs": same_inputs,
            "identical_answers": {k: other["answers_sha256"][k] == manifest["answers_sha256"][k] for k in MODEL_KEYS}}


def main(argv=None):
    parser = argparse.ArgumentParser(description="NIRVA evaluation v2: base model vs base + LoRA adapter.")
    parser.add_argument("--config", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="verify everything; do not load model weights")
    mode.add_argument("--run", action="store_true", help="generate answers and write the results directory")
    parser.add_argument("--ids", help="comma-separated question ids (partial run)")
    parser.add_argument("--output-dir", type=Path, help="results directory to create (must not exist)")
    parser.add_argument("--compare-with", type=Path, help="earlier results directory to compare answers with")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    config_path = args.config.resolve()
    ecfg = json.loads(config_path.read_text(encoding="utf-8"))
    try:
        pre = preflight(ecfg, args)
        if args.compare_with and not (args.compare_with / "eval_manifest.json").exists():
            raise SetupError(f"--compare-with: {args.compare_with} has no eval_manifest.json")
    except (SetupError, FileNotFoundError, KeyError) as error:
        print(f"PRE-FLIGHT FAILED: {error}\nNothing was generated or written.")
        return 1
    print("PRE-FLIGHT PASSED")
    print(json.dumps({"base_model": pre["verified"], "adapter_files_sha256": pre["adapter"]["files_sha256"],
                      "leakage": pre["leakage"], "generation": pre["settings"],
                      "questions": [q["id"] for q in pre["questions"]], "output_dir": str(pre["out"])}, indent=2))
    if args.dry_run:
        print("Dry run: model weights not loaded; nothing written.")
        return 0

    results, timings, sanity = run_models(pre, ecfg)
    # Inputs must be unchanged after generation (nothing may write to them).
    if adapter_checksums(ecfg) != ecfg["adapter"]["files_sha256"] or ft.check_files(pre["tcfg"]) != pre["verified"]:
        print("FAILED: adapter, base model or data checksums changed during the run; no results written.")
        return 1
    manifest = build_manifest(pre, ecfg, config_path, timings, sanity, results)
    if args.compare_with:
        manifest["reproducibility"] = compare(manifest, args.compare_with)
    auto = automated(pre["questions"], results)

    out = pre["out"]
    out.mkdir(parents=True, exist_ok=False)
    for key, desc in (("base", "base model"), ("adapter", "base model + exp1 LoRA adapter (unmerged)")):
        write_json(out / f"{key}_answers.json", {"model": key, "description": desc,
                                                 "answers_sha256": manifest["answers_sha256"][key],
                                                 "answers": results[key]})
    write_json(out / "automated_checks.json", {
        "note": "Pattern-based flags and signals. Never a pass; see human_review.json for verdicts.",
        "results": auto})
    write_json(out / "human_review.json", human_review_sheet(pre["questions"]))
    (out / "comparison_report.md").write_text(
        render_report(manifest, pre["questions"], pre["grading"], results, auto), encoding="utf-8")
    manifest["outputs_sha256"] = {p.name: sha256_file(p) for p in sorted(out.iterdir())}
    write_json(out / "eval_manifest.json", manifest)

    print(f"EVALUATION COMPLETE: {out}")
    print(json.dumps({"answers_sha256": manifest["answers_sha256"], "sanity": sanity, "timings": timings,
                      **({"reproducibility": manifest["reproducibility"]} if args.compare_with else {})}, indent=2))
    return 0 if sanity["matches_base"] else 1


if __name__ == "__main__":
    sys.exit(main())
