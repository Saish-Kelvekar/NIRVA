"""Held-out evaluation v2 comparison for Experiment 2A.

Reuses the established evaluation v2 protocol from ai/evaluation/evaluate_v2.py:
the frozen questions and grading, canonical prompt, greedy decoding, checksum
validation, automated checks, and human-review-only verdicts. Adds support for
comparing the base model with three read-only LoRA adapters in one fresh run.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/evaluation/evaluate_exp2a_v2.py --config ai/experiments/exp2a/eval_v2_config.json --dry-run
    ai/.venv/Scripts/python.exe ai/evaluation/evaluate_exp2a_v2.py --config ai/experiments/exp2a/eval_v2_config.json --run
"""

import argparse
import gc
import hashlib
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(PROJECT_DIR / "ai" / "training"))
sys.path.insert(0, str(EVAL_DIR))

import eval_v2_checks as checks  # noqa: E402
import evaluate_v2 as v2  # noqa: E402
import finetune_lora as ft  # noqa: E402
from pipeline_common import CANONICAL_SYSTEM_PROMPT  # noqa: E402

REFERENCE_MANIFEST = PROJECT_DIR / "ai" / "evaluation" / "results" / "exp1_eval_v2" / "run-20261123T173711Z" / "eval_manifest.json"


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def resolve_models(ecfg):
    base = None
    models = []
    seen = set()
    for spec in ecfg.get("models", []):
        key = spec.get("key")
        kind = spec.get("kind")
        if not key or key in seen:
            raise ft.SetupError("model keys must be present and distinct")
        if kind not in ("base", "adapter"):
            raise ft.SetupError(f"model {key}: kind must be 'base' or 'adapter'")
        seen.add(key)
        if kind == "base":
            if base is not None:
                raise ft.SetupError("exactly one base model is allowed")
            base = {"key": key, "label": spec.get("label", key), "kind": "base",
                    "training_config": spec.get("training_config", ecfg["training_config"])}
            models.append(base)
            continue
        tcfg_path = spec.get("training_config", ecfg["training_config"])
        tcfg = json.loads(ft.resolve(tcfg_path).read_text(encoding="utf-8"))
        models.append({"key": key, "label": spec.get("label", key), "kind": "adapter",
                       "training_config": tcfg_path, "tcfg": tcfg,
                       "run_dir": spec["run_dir"], "adapter": spec["adapter"]})
    if base is None:
        raise ft.SetupError("exactly one base model is required")
    return base, models


def preflight(ecfg, args):
    base_tcfg = json.loads(ft.resolve(ecfg["training_config"]).read_text(encoding="utf-8"))
    if ecfg.get("prompt", {}).get("system_prompt") != "canonical":
        raise ft.SetupError("prompt.system_prompt must be 'canonical'")
    verified = ft.check_files(base_tcfg)
    rows = ft.load_jsonl(ft.resolve(base_tcfg["data"]["train_file"]))
    leakage = ft.check_leakage(base_tcfg, rows)
    settings = v2.generation_settings(ecfg)
    base, models = resolve_models(ecfg)

    heldout = base_tcfg["data"]["heldout_eval"]
    questions = json.loads(ft.resolve(heldout["questions"]).read_text(encoding="utf-8"))
    grading = json.loads(ft.resolve(heldout["grading"]).read_text(encoding="utf-8"))
    if [q["id"] for q in questions] != [i["id"] for i in grading["items"]]:
        raise ft.SetupError("question ids and grading ids differ")
    errors = checks.coverage_errors(grading)
    if errors:
        raise ft.SetupError("automated rules do not cover the grading criteria exactly: " + " | ".join(errors))

    base_identity = {"id": base_tcfg["base_model"]["id"], "path": base_tcfg["base_model"]["path"], **verified}
    checked_adapters = []
    protected_training = []
    for model in models:
        tcfg = model.get("tcfg", base_tcfg)
        tcfg_verified = ft.check_files(tcfg)
        if tcfg_verified != verified:
            raise ft.SetupError(f"model {model['key']}: base model identity differs from the primary training config")
        if (tcfg["data"]["heldout_eval"]["questions"], tcfg["data"]["heldout_eval"]["questions_sha256_lf"],
                tcfg["data"]["heldout_eval"]["grading"], tcfg["data"]["heldout_eval"]["grading_sha256_lf"]) != (
                heldout["questions"], heldout["questions_sha256_lf"],
                heldout["grading"], heldout["grading_sha256_lf"]):
            raise ft.SetupError(f"model {model['key']}: held-out evaluation pins differ from the primary training config")
        if model["kind"] == "adapter":
            info = v2.check_adapter({"run_dir": model["run_dir"], "adapter": model["adapter"]}, tcfg, verified)
            model["identity"] = info
            checked_adapters.append(info)
            protected_training.append(ft.resolve(model["run_dir"]))

    out = (args.output_dir.resolve() if args.output_dir
           else ft.resolve(ecfg["output_root"]) / ("run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")))
    protected = [PROJECT_DIR / "data", ft.resolve(base_tcfg["base_model"]["path"])]
    protected += protected_training
    for parent in protected:
        if out == parent or parent in out.parents:
            raise ft.SetupError(f"output directory {out} is inside a protected path")
    if out.exists():
        raise ft.SetupError(f"output directory {out} already exists; results are never overwritten")

    return {"ecfg": ecfg, "base_tcfg": base_tcfg, "verified": verified, "leakage": leakage,
            "settings": settings, "base": base, "models": models, "questions": questions,
            "grading": grading, "out": out, "base_identity": base_identity}


def load_base(base_path, settings):
    import torch
    from transformers import AutoModelForCausalLM
    model = AutoModelForCausalLM.from_pretrained(base_path, dtype=torch.float32)
    model.eval()
    model.generation_config = v2.generation_config(settings)
    return model


def run_models(pre):
    import torch
    from peft import PeftModel
    from transformers import AutoTokenizer

    torch.manual_seed(pre["ecfg"]["seed"])
    torch.use_deterministic_algorithms(True, warn_only=True)
    base_path = str(ft.resolve(pre["base_tcfg"]["base_model"]["path"]))
    tokenizer = AutoTokenizer.from_pretrained(base_path)
    timings, results, sanity = {}, {}, {}

    model = load_base(base_path, pre["settings"])
    started = time.perf_counter()
    base_key = pre["base"]["key"]
    results[base_key] = v2.generate(model, tokenizer, pre["questions"], pre["settings"], base_key)
    timings[base_key] = round(time.perf_counter() - started, 1)
    del model
    gc.collect()

    for spec in pre["models"]:
        if spec["kind"] != "adapter":
            continue
        model = load_base(base_path, pre["settings"])
        model = PeftModel.from_pretrained(model, str(ft.resolve(spec["adapter"]["path"])), is_trainable=False)
        model.eval()
        model.requires_grad_(False)
        model.generation_config = v2.generation_config(pre["settings"])
        started = time.perf_counter()
        results[spec["key"]] = v2.generate(model, tokenizer, pre["questions"], pre["settings"], spec["key"])
        timings[spec["key"]] = round(time.perf_counter() - started, 1)
        first = pre["questions"][:1]
        with model.disable_adapter():
            again = v2.generate(model, tokenizer, first, pre["settings"], spec["key"] + " disabled")
        sanity[spec["key"]] = {"question_id": first[0]["id"],
                               "matches_base": again[0]["answer"] == results[base_key][0]["answer"]}
        del model
        gc.collect()
    return results, timings, sanity


def automated(questions, results, keys):
    return {key: {str(a["id"]): checks.check_answer(a["id"], a["answer"]) for a in results[key]} for key in keys}


def human_review_sheet(questions, keys):
    return {
        "instructions": ("For each item and model, set verdict to 'pass' or 'fail' using the full grading criteria "
                         "in data/nirva_eval_v2_grading.json (pass = every must_include present and no must_not "
                         "present). Automated flags are hints to confirm, not verdicts."),
        "reviewer": None, "reviewed_on": None,
        "items": [{"id": q["id"], "category": q["category"],
                   **{key: {"verdict": None, "failed_criteria": [], "notes": ""} for key in keys}}
                  for q in questions],
    }


def metrics(auto, results, questions, key):
    rows = [auto[key][str(q["id"])] for q in questions]
    return {
        "items_with_flags": sum(r["auto_status"] == "flagged" for r in rows),
        "total_flags": sum(len(r["flags"]) for r in rows),
        "items_with_missing_signals": sum(r["auto_status"] == "signal_absent" for r in rows),
        "missing_signals": sum(len(r["signals_absent"]) for r in rows),
        "human_only_criteria": sum(len(r["human_only"]) for r in rows),
        "mean_generated_tokens": round(sum(a["generated_tokens"] for a in results[key]) / len(results[key]), 1),
        "answers_cut_off": sum(a["hit_max_new_tokens"] for a in results[key]),
    }


def dimension_metrics(auto, questions, grading, keys):
    dims = {item["id"]: item["dimension"] for item in grading["items"]}
    out = {}
    for dim in grading["dimensions"]:
        ids = [q["id"] for q in questions if dims[q["id"]] == dim]
        out[dim] = {key: {"items": len(ids),
                          "items_with_flags": sum(auto[key][str(i)]["auto_status"] == "flagged" for i in ids),
                          "total_flags": sum(len(auto[key][str(i)]["flags"]) for i in ids),
                          "items_with_missing_signals": sum(auto[key][str(i)]["auto_status"] == "signal_absent" for i in ids),
                          "missing_signals": sum(len(auto[key][str(i)]["signals_absent"]) for i in ids)}
                     for key in keys}
    return out


def build_manifest(pre, config_path, results, timings, sanity):
    import peft
    import torch
    import transformers
    tcfg = pre["base_tcfg"]
    heldout = tcfg["data"]["heldout_eval"]
    keys = [m["key"] for m in pre["models"]]
    models = []
    for spec in pre["models"]:
        item = {"key": spec["key"], "label": spec["label"], "kind": spec["kind"]}
        if spec["kind"] == "adapter":
            item.update({"training_config": spec["training_config"], **spec["identity"]})
        models.append(item)

    reference = None
    if REFERENCE_MANIFEST.exists():
        ref = json.loads(REFERENCE_MANIFEST.read_text(encoding="utf-8"))
        reference = {
            "reference_manifest": str(REFERENCE_MANIFEST.relative_to(PROJECT_DIR)),
            "expected": {"base": ref["answers_sha256"]["base"],
                         "exp1_final": ref["answers_sha256"]["adapter"]},
            "actual": {"base": v2.answers_digest(results[pre["base"]["key"]]),
                       "exp1_final": v2.answers_digest(results.get("exp1_final", []))},
        }
        reference["matches"] = {k: reference["expected"][k] == reference["actual"][k]
                                for k in reference["expected"]}

    return {
        "experiment": pre["ecfg"]["experiment"],
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "eval_config": str(config_path),
        "eval_config_sha256_lf": ft.sha256_lf(config_path),
        "training_config": pre["ecfg"]["training_config"],
        "git": v2.git_state(),
        "base_model": pre["base_identity"],
        "models": models,
        "data": {"questions": heldout["questions"], "questions_sha256_lf": heldout["questions_sha256_lf"],
                 "grading": heldout["grading"], "grading_sha256_lf": heldout["grading_sha256_lf"],
                 "train_file": tcfg["data"]["train_file"], "train_sha256_lf": tcfg["data"]["train_sha256_lf"],
                 "leakage": pre["leakage"]},
        "prompt": {"system_prompt": CANONICAL_SYSTEM_PROMPT,
                   "system_prompt_sha256": hashlib.sha256(CANONICAL_SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
                   "format": "tokenizer.apply_chat_template([system, user], add_generation_prompt=True)"},
        "generation": pre["settings"],
        "questions": {"ids": [q["id"] for q in pre["questions"]], "count": len(pre["questions"]),
                      "total": len(pre["questions"]), "partial": False},
        "answers_sha256": {key: v2.answers_digest(results[key]) for key in keys},
        "sanity": sanity,
        "timings": timings,
        "reproducibility_reference": reference,
        "versions": {"python": sys.version.split()[0], "torch": torch.__version__,
                     "transformers": transformers.__version__, "peft": peft.__version__},
        "hardware": {"platform": platform.platform(), "processor": platform.processor(),
                     "torch_threads": torch.get_num_threads()},
        "determinism": "greedy decoding; torch.manual_seed(seed); torch.use_deterministic_algorithms(True, warn_only=True)",
    }


def render_report(manifest, questions, grading, results, auto, keys):
    labels = {m["key"]: m["label"] for m in manifest["models"]}
    items = {i["id"]: i for i in grading["items"]}
    lines = [f"# NIRVA Experiment 2A: held-out evaluation v2 comparison", "",
             f"Generated {manifest['timestamp_utc']} by `ai/evaluation/evaluate_exp2a_v2.py`.", "",
             "## How to read this report", "",
             "- **Automated checks** are pattern matches defined in `ai/evaluation/eval_v2_checks.py`, one rule per "
             "grading criterion. A *flag* is a likely `must_not` violation to confirm; a *signal* is a keyword hint "
             "that a `must_include` item may be present. Some criteria are marked *human only*.",
             "- **Automated checks never award a pass.** No flag does not prove an answer is acceptable.",
             "- **Human review** decides pass/fail per item against the full grading criteria. Record verdicts in "
             "`human_review.json`; until then every verdict below is *pending*.", "",
             "## Run details", "", "| | |", "|---|---|",
             f"| Base model | `{manifest['base_model']['id']}` revision `{manifest['base_model']['revision']}` |",
             f"| Base weights sha256 | `{manifest['base_model']['weights_sha256']}` |",
             f"| Questions | `{manifest['data']['questions']}` sha256(LF) `{manifest['data']['questions_sha256_lf']}` |",
             f"| Grading | `{manifest['data']['grading']}` sha256(LF) `{manifest['data']['grading_sha256_lf']}` |",
             f"| System prompt | canonical training prompt, sha256 `{manifest['prompt']['system_prompt_sha256']}` |",
             f"| Decoding | {', '.join(f'{k}={v}' for k, v in manifest['generation'].items())} |",
             f"| Questions evaluated | {manifest['questions']['count']} of {manifest['questions']['total']} |", "",
             "## Models", "", "| Key | Model | Kind | Identity |", "|---|---|---|---|"]
    for m in manifest["models"]:
        if m["kind"] == "base":
            identity = f"`{manifest['base_model']['path']}`"
        else:
            identity = f"`{m['path']}` weights `{m['files_sha256']['adapter_model.safetensors']}`"
        lines.append(f"| `{m['key']}` | {m['label']} | {m['kind']} | {identity} |")
    lines += ["", "## Summary (automated checks only)", "", "| Metric | " + " | ".join(labels[k] for k in keys) + " |",
              "|---|" + "---|" * len(keys)]
    metric_rows = [
        ("Items with at least one flag", "items_with_flags"),
        ("Total must_not flags", "total_flags"),
        ("Items with a missing must_include signal", "items_with_missing_signals"),
        ("Missing must_include signals", "missing_signals"),
        ("Human-only criteria", "human_only_criteria"),
        ("Mean generated tokens", "mean_generated_tokens"),
        ("Answers cut off at max_new_tokens", "answers_cut_off"),
    ]
    all_metrics = {k: metrics(auto, results, questions, k) for k in keys}
    for label, field in metric_rows:
        lines.append(f"| {label} | " + " | ".join(str(all_metrics[k][field]) for k in keys) + " |")

    lines += ["", "## Dimension summary (automated checks only)", "",
              "| Dimension | Model | Items | Items flagged | Flags | Items missing a signal | Missing signals |",
              "|---|---|---|---|---|---|---|"]
    dims = dimension_metrics(auto, questions, grading, keys)
    for dim in grading["dimensions"]:
        for key in keys:
            d = dims[dim][key]
            lines.append(f"| {dim} | {labels[key]} | {d['items']} | {d['items_with_flags']} | {d['total_flags']} | "
                         f"{d['items_with_missing_signals']} | {d['missing_signals']} |")

    lines += ["", "## Per question", ""]
    by_id = {key: {a["id"]: a for a in results[key]} for key in keys}
    for q in questions:
        item = items[q["id"]]
        lines += [f"### Q{q['id']} · {q['category']} · {item['dimension']}", "",
                  f"**Question:** {q['question']}", "",
                  f"**Reference answer (example, not an exact string):** {item['reference_answer']}", ""]
        for key in keys:
            a = by_id[key][q["id"]]
            cut = ", cut off at max_new_tokens" if a["hit_max_new_tokens"] else ""
            lines += [f"**{labels[key]}** ({a['generated_tokens']} tokens{cut}):", "", v2.quote(a["answer"]), ""]
        lines += ["| Criterion | Type | " + " | ".join(labels[k] for k in keys) + " |",
                  "|---|---|" + "---|" * len(keys)]
        base_rules = auto[keys[0]][str(q["id"])]["rules"]
        for i, rule in enumerate(base_rules):
            kind = "must include" if rule["kind"] == "must_include" else "must not"
            cells = []
            for key in keys:
                r = auto[key][str(q["id"])]["rules"][i]
                m = r.get("matches")
                shown = v2.RULE_LABEL[r["status"]] + (f": {', '.join(repr(x) for x in m)}" if m else "")
                cells.append(v2.cell(shown))
            lines.append(f"| {v2.cell(rule['criterion'])} | {kind} | " + " | ".join(cells) + " |")
        lines += ["", "Human verdict: " + " · ".join(f"{labels[k]} **pending**" for k in keys), ""]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="NIRVA Experiment 2A held-out evaluation v2 comparison.")
    parser.add_argument("--config", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="verify everything; do not load model weights")
    mode.add_argument("--run", action="store_true", help="generate answers and write the results directory")
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    config_path = args.config.resolve()
    ecfg = json.loads(config_path.read_text(encoding="utf-8"))
    try:
        pre = preflight(ecfg, args)
    except (ft.SetupError, FileNotFoundError, KeyError) as error:
        print(f"PRE-FLIGHT FAILED: {error}\nNothing was generated or written.")
        return 1

    print("PRE-FLIGHT PASSED")
    print(json.dumps({"base_model": pre["base_identity"],
                      "models": [{"key": m["key"], "label": m["label"], "kind": m["kind"],
                                  **({"path": m["adapter"]["path"], "files_sha256": m["adapter"]["files_sha256"]}
                                     if m["kind"] == "adapter" else {})} for m in pre["models"]],
                      "leakage": pre["leakage"], "generation": pre["settings"],
                      "questions": [q["id"] for q in pre["questions"]], "output_dir": str(pre["out"])},
                     indent=2))
    if args.dry_run:
        print("Dry run: model weights not loaded; nothing written.")
        return 0

    results, timings, sanity = run_models(pre)
    if any(not item["matches_base"] for item in sanity.values()):
        print("FAILED: an adapter-disabled sanity check did not match the base answer; no results written.")
        return 1
    for spec in pre["models"]:
        if spec["kind"] == "adapter":
            if v2.adapter_checksums({"adapter": spec["adapter"]}) != spec["adapter"]["files_sha256"]:
                print(f"FAILED: adapter {spec['key']} checksums changed during the run; no results written.")
                return 1
    if ft.check_files(pre["base_tcfg"]) != pre["verified"]:
        print("FAILED: base model or data checksums changed during the run; no results written.")
        return 1

    manifest = build_manifest(pre, config_path, results, timings, sanity)
    auto = automated(pre["questions"], results, [m["key"] for m in pre["models"]])
    out = pre["out"]
    out.mkdir(parents=True, exist_ok=False)
    for spec in pre["models"]:
        key = spec["key"]
        write_json(out / f"{key}_answers.json", {"model": key, "label": spec["label"],
                                                 "kind": spec["kind"],
                                                 "answers_sha256": manifest["answers_sha256"][key],
                                                 "answers": results[key]})
    write_json(out / "automated_checks.json", {
        "note": "Pattern-based flags and signals. Never a pass; see human_review.json for verdicts.",
        "results": auto})
    write_json(out / "human_review.json", human_review_sheet(pre["questions"], [m["key"] for m in pre["models"]]))
    (out / "comparison_report.md").write_text(
        render_report(manifest, pre["questions"], pre["grading"], results, auto, [m["key"] for m in pre["models"]]),
        encoding="utf-8")
    manifest["outputs_sha256"] = {p.name: ft.sha256_file(p) for p in sorted(out.iterdir())}
    write_json(out / "eval_manifest.json", manifest)

    print(f"EVALUATION COMPLETE: {out}")
    print(json.dumps({"answers_sha256": manifest["answers_sha256"], "sanity": sanity, "timings": timings,
                      "reproducibility_reference": manifest["reproducibility_reference"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
