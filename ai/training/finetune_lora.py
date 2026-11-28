"""LoRA fine-tuning for NIRVA experiments (CPU-friendly, no extra dependencies).

Reads an experiment config (e.g. ai/experiments/exp1/config.json) and runs in
exactly one of three modes:

  --dry-run  Verify everything without loading the model weights: config,
             dataset and eval checksums, base-model revision and weights
             checksum, canonical system prompt, example counts, chat-template
             tokenisation (prompt must be an exact token prefix), sequence
             lengths (no truncation), eval v2 independence, and the schedule.
  --probe    Dry-run checks, then load the model, attach LoRA and time one
             forward + backward pass on the longest example. No optimizer
             step, nothing saved. Reports memory use and estimated run time.
  --train    Run the experiment. Writes only to a new run directory under
             the config's output root; the base model is never modified.

Loss is computed on assistant tokens only. There is no checkpoint selection
on evaluation data: the schedule is fixed, and an adapter is saved after
every epoch for later analysis.

Usage (from the project root):
    ai/.venv/Scripts/python.exe ai/training/finetune_lora.py --config ai/experiments/exp1/config.json --dry-run
    ai/.venv/Scripts/python.exe ai/training/finetune_lora.py --config ai/experiments/exp1/config.json --probe
    ai/.venv/Scripts/python.exe ai/training/finetune_lora.py --config ai/experiments/exp1/config.json --train
"""

import argparse
import hashlib
import json
import math
import platform
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[2]
EVAL_DIR = PROJECT_DIR / "ai" / "evaluation"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(EVAL_DIR))

import quality_checks as qc  # noqa: E402
from pipeline_common import CANONICAL_SYSTEM_PROMPT, message_errors  # noqa: E402
from validate_facts import normalise_text  # noqa: E402


class SetupError(Exception):
    """A pre-flight check failed; nothing was trained or written."""


# ---------------------------------------------------------------------------
# Pre-flight checks (no model weights loaded)
# ---------------------------------------------------------------------------

def sha256_lf(path):
    """SHA-256 of a text file with CRLF normalised to LF (same on every OS)."""
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve(rel):
    return (PROJECT_DIR / rel).resolve()


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def check_files(cfg):
    """Verify dataset, eval and base-model files against the pinned checksums."""
    data = cfg["data"]
    pins = [(data["train_file"], data["train_sha256_lf"]),
            (data["heldout_eval"]["questions"], data["heldout_eval"]["questions_sha256_lf"]),
            (data["heldout_eval"]["grading"], data["heldout_eval"]["grading_sha256_lf"]),
            (data["comparison_eval"]["questions"], data["comparison_eval"]["questions_sha256_lf"])]
    for rel, expected in pins:
        actual = sha256_lf(resolve(rel))
        if actual != expected:
            raise SetupError(f"{rel}: checksum {actual} does not match the config ({expected}). "
                             "Update the config only if this change is intended and validated.")
    base = cfg["base_model"]
    model_dir = resolve(base["path"])
    meta = model_dir / ".cache" / "huggingface" / "download" / "config.json.metadata"
    revision = meta.read_text(encoding="utf-8").splitlines()[0].strip() if meta.exists() else None
    if revision != base["revision"]:
        raise SetupError(f"base model revision {revision!r} does not match the config ({base['revision']})")
    weights = sha256_file(model_dir / base["weights_file"])
    if weights != base["weights_sha256"]:
        raise SetupError(f"base model weights checksum {weights} does not match the config")
    return {"revision": revision, "weights_sha256": weights}


def check_records(cfg, rows):
    data = cfg["data"]
    problems = []
    for i, r in enumerate(rows, start=1):
        errs = message_errors(r)
        if errs:
            problems.append(f"line {i}: {'; '.join(errs)}")
        elif r["messages"][0]["content"] != CANONICAL_SYSTEM_PROMPT:
            problems.append(f"line {i}: system prompt is not the canonical prompt")
    behaviour = sum(str(r.get("source_fact_id", "")).startswith("BEHAVIOUR") for r in rows)
    counts = {"examples": len(rows), "knowledge": len(rows) - behaviour, "behaviour": behaviour}
    expected = {"examples": data["expected_examples"], "knowledge": data["expected_knowledge"],
                "behaviour": data["expected_behaviour"]}
    if counts != expected:
        problems.append(f"counts {counts} differ from the config {expected}")
    if len({normalise_text(r["messages"][1]["content"]) for r in rows if not message_errors(r)}) != len(rows):
        problems.append("duplicate questions in the training file")
    if problems:
        raise SetupError("training data failed checks: " + " | ".join(problems))
    return counts


def check_leakage(cfg, rows):
    """Eval v2 must not overlap training; eval v1 overlap is reported, not fatal."""
    train_qs = [r["messages"][1]["content"] for r in rows]
    t = qc.THRESHOLDS

    def overlaps(eval_path):
        found = []
        for item in json.loads(resolve(eval_path).read_text(encoding="utf-8")):
            for q in train_qs:
                char, word = qc.question_similarity(item["question"], q)
                if (normalise_text(item["question"]) == normalise_text(q)
                        or char >= t["eval_char"] or word >= t["eval_word"]):
                    found.append((item["id"], round(char, 2), round(word, 2)))
        return found

    v2 = overlaps(cfg["data"]["heldout_eval"]["questions"])
    if v2:
        raise SetupError(f"eval v2 overlaps training (id, char, word): {v2}")
    return {"eval_v2_overlaps": 0, "eval_v1_overlaps": sorted({i for i, _, _ in overlaps(cfg["data"]["comparison_eval"]["questions"])})}


def tokenize(cfg, rows, tokenizer):
    """input_ids and labels per example; system and user tokens masked with -100."""
    max_len = cfg["training"]["max_seq_length"]
    out = []
    for i, r in enumerate(rows, start=1):
        msgs = r["messages"]
        prompt = tokenizer.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
        full = tokenizer.apply_chat_template(msgs, tokenize=False)
        if not full.startswith(prompt):
            raise SetupError(f"line {i}: chat template prompt is not a text prefix of the full conversation")
        p_ids = tokenizer(prompt, add_special_tokens=False).input_ids
        f_ids = tokenizer(full, add_special_tokens=False).input_ids
        if f_ids[:len(p_ids)] != p_ids:
            raise SetupError(f"line {i}: prompt tokens are not a prefix of the full sequence")
        if len(f_ids) > max_len:
            raise SetupError(f"line {i}: {len(f_ids)} tokens exceeds max_seq_length {max_len} (no truncation)")
        out.append({"input_ids": f_ids, "labels": [-100] * len(p_ids) + f_ids[len(p_ids):],
                    "example_id": r.get("example_id")})
    return out


def schedule(cfg, n):
    tr = cfg["training"]
    per_epoch = math.ceil(n / tr["gradient_accumulation_steps"])
    return {"optimizer_steps_per_epoch": per_epoch, "total_optimizer_steps": per_epoch * tr["epochs"],
            "effective_batch_size": tr["per_step_batch_size"] * tr["gradient_accumulation_steps"]}


def preflight(cfg):
    from transformers import AutoTokenizer

    files = check_files(cfg)
    rows = load_jsonl(resolve(cfg["data"]["train_file"]))
    counts = check_records(cfg, rows)
    leakage = check_leakage(cfg, rows)
    tokenizer = AutoTokenizer.from_pretrained(str(resolve(cfg["base_model"]["path"])))
    examples = tokenize(cfg, rows, tokenizer)
    lengths = [len(e["input_ids"]) for e in examples]
    supervised = [sum(1 for x in e["labels"] if x != -100) for e in examples]
    return {
        "files": files, "counts": counts, "leakage": leakage, "examples": examples, "tokenizer": tokenizer,
        "rows": rows,
        "token_stats": {"max_len": max(lengths), "min_len": min(lengths), "total_tokens": sum(lengths),
                        "supervised_tokens": sum(supervised)},
        "schedule": schedule(cfg, len(examples)),
    }


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

def load_model(cfg):
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM

    tr, lc = cfg["training"], cfg["lora"]
    if tr["device"] != "cpu" or tr["dtype"] != "float32":
        raise SetupError("this script supports device=cpu, dtype=float32 only")
    model = AutoModelForCausalLM.from_pretrained(str(resolve(cfg["base_model"]["path"])), dtype=torch.float32)
    model.config.use_cache = False
    model = get_peft_model(model, LoraConfig(
        r=lc["r"], lora_alpha=lc["lora_alpha"], lora_dropout=lc["lora_dropout"], bias=lc["bias"],
        target_modules=lc["target_modules"], task_type="CAUSAL_LM"))
    trainable = sum(p.numel() for p in model.parameters() if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    return model, {"trainable_params": trainable, "total_params": total}


def memory_gib():
    import psutil
    info = psutil.Process().memory_info()
    peak = getattr(info, "peak_wset", None) or getattr(info, "rss", 0)
    return round(info.rss / 2**30, 2), round(peak / 2**30, 2)


def seed_everything(seed):
    import torch
    random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True, warn_only=True)


# ---------------------------------------------------------------------------
# Modes
# ---------------------------------------------------------------------------

def run_probe(cfg, pre):
    import torch
    seed_everything(cfg["training"]["seed"])
    t0 = time.time()
    model, params = load_model(cfg)
    load_s = time.time() - t0
    model.train()
    longest = max(pre["examples"], key=lambda e: len(e["input_ids"]))
    ids = torch.tensor([longest["input_ids"]])
    labels = torch.tensor([longest["labels"]])
    timings = []
    for _ in range(2):  # the first pass includes one-off warm-up cost
        t = time.time()
        loss = model(input_ids=ids, labels=labels).loss
        loss.backward()
        timings.append(time.time() - t)
        model.zero_grad(set_to_none=True)
    rss, peak = memory_gib()
    per_token = timings[-1] / len(longest["input_ids"])
    epoch_s = per_token * pre["token_stats"]["total_tokens"]
    return {"model_load_seconds": round(load_s, 1), **params,
            "longest_example_tokens": len(longest["input_ids"]),
            "forward_backward_seconds": [round(x, 2) for x in timings], "initial_loss": round(loss.item(), 4),
            "rss_gib": rss, "peak_gib": peak,
            "estimated_seconds_per_epoch": round(epoch_s), "estimated_total_minutes": round(
                epoch_s * cfg["training"]["epochs"] / 60, 1)}


def run_train(cfg, pre, config_path):
    import peft
    import torch
    import transformers
    from torch.optim.lr_scheduler import LambdaLR

    tr = cfg["training"]
    root = resolve(cfg["output"]["root"])
    base_dir = resolve(cfg["base_model"]["path"])
    if base_dir == root or base_dir in root.parents:
        raise SetupError("output root is inside the base model directory")
    run_dir = root / ("run-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
    run_dir.mkdir(parents=True, exist_ok=False)

    manifest = {
        "experiment": cfg["experiment"], "status": "running", "config_file": str(config_path),
        "config": cfg, "started_utc": datetime.now(timezone.utc).isoformat(),
        "base_model": {**cfg["base_model"], "verified": pre["files"]},
        "data": {"counts": pre["counts"], "token_stats": pre["token_stats"], "leakage": pre["leakage"],
                 "train_sha256_lf": cfg["data"]["train_sha256_lf"]},
        "schedule": pre["schedule"],
        "versions": {"python": sys.version.split()[0], "torch": torch.__version__,
                     "transformers": transformers.__version__, "peft": peft.__version__},
        "hardware": {"platform": platform.platform(), "processor": platform.processor(),
                     "torch_threads": torch.get_num_threads()},
    }
    (run_dir / "config.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")

    def write_manifest():
        (run_dir / "run_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    write_manifest()
    fit = None
    if cfg.get("training_fit", {}).get("enabled"):
        try:
            import train_fit
            fit = train_fit.TrainingFitRunner(cfg, pre["rows"], pre["tokenizer"], run_dir, config_path)
        except Exception as error:
            manifest.update(status="failed", finished_utc=datetime.now(timezone.utc).isoformat(),
                            failure={"stage": "training_fit_setup", "error": str(error)})
            write_manifest()
            raise SetupError(f"training-fit setup failed: {error}") from error
        manifest["training_fit"] = {
            "results_run": train_fit.display_path(fit.run_dir),
            "rubric_version": train_fit.rubric.RUBRIC_VERSION, "epochs": []}
        write_manifest()

    seed_everything(tr["seed"])
    model, params = load_model(cfg)
    manifest["model_params"] = params
    model.train()
    trainable = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(trainable, lr=tr["learning_rate"], weight_decay=tr["weight_decay"])
    total, warmup = pre["schedule"]["total_optimizer_steps"], tr["warmup_steps"]
    scheduler = LambdaLR(optimizer, lambda s: (s + 1) / warmup if s < warmup
                         else max(0.0, (total - s) / max(1, total - warmup)))

    examples, accum = pre["examples"], tr["gradient_accumulation_steps"]
    generator = torch.Generator().manual_seed(tr["seed"])
    log_path, step, t_start = run_dir / "train_log.jsonl", 0, time.time()
    with open(log_path, "w", encoding="utf-8") as log:
        for epoch in range(1, tr["epochs"] + 1):
            order = torch.randperm(len(examples), generator=generator).tolist()
            optimizer.zero_grad(set_to_none=True)
            group_loss, group_n, epoch_losses = 0.0, 0, []
            for position, idx in enumerate(order, start=1):
                ex = examples[idx]
                loss = model(input_ids=torch.tensor([ex["input_ids"]]),
                             labels=torch.tensor([ex["labels"]])).loss
                (loss / accum).backward()
                group_loss += loss.item()
                group_n += 1
                epoch_losses.append(loss.item())
                if group_n == accum or position == len(order):
                    if group_n != accum:  # last, smaller group: rescale to a true mean
                        for p in trainable:
                            if p.grad is not None:
                                p.grad.mul_(accum / group_n)
                    grad_norm = torch.nn.utils.clip_grad_norm_(trainable, tr["max_grad_norm"]).item()
                    optimizer.step()
                    scheduler.step()
                    optimizer.zero_grad(set_to_none=True)
                    step += 1
                    log.write(json.dumps({"epoch": epoch, "step": step, "loss": round(group_loss / group_n, 5),
                                          "grad_norm": round(grad_norm, 4), "lr": scheduler.get_last_lr()[0],
                                          "elapsed_s": round(time.time() - t_start, 1)}) + "\n")
                    log.flush()
                    print(f"epoch {epoch} step {step}/{total} loss {group_loss / group_n:.4f}")
                    group_loss, group_n = 0.0, 0
            ckpt = run_dir / "checkpoints" / f"epoch-{epoch}"
            model.save_pretrained(str(ckpt))
            manifest.setdefault("epochs", []).append({"epoch": epoch, "mean_loss": round(sum(epoch_losses) / len(epoch_losses), 5),
                                                      "checkpoint": str(ckpt.relative_to(PROJECT_DIR)),
                                                      "elapsed_s": round(time.time() - t_start, 1)})
            write_manifest()
            if fit:
                try:
                    fit_summary = fit.evaluate_epoch(model, epoch, ckpt, optimizer, scheduler, step, generator)
                except Exception as error:
                    failure = {"stage": "training_fit", "epoch": epoch,
                               "checkpoint": str(ckpt.relative_to(PROJECT_DIR)), "error": str(error)}
                    manifest.update(status="failed", finished_utc=datetime.now(timezone.utc).isoformat(),
                                    failure=failure)
                    manifest["training_fit"]["failure"] = failure
                    write_manifest()
                    try:
                        fit.record_failure(error, epoch, ckpt)
                    except Exception:
                        pass
                    raise SetupError(f"training-fit evaluation failed after epoch {epoch}; "
                                     f"checkpoint preserved at {ckpt}: {error}") from error
                manifest["training_fit"]["epochs"].append({
                    "epoch": epoch,
                    "epoch_dir": train_fit.display_path(fit.run_dir / f"epoch-{epoch:02d}"),
                    "verdicts": fit_summary["verdicts"],
                    "core_correct": fit_summary["core_correct"],
                    "full_complete": fit_summary["full_complete"],
                    "isolation": fit_summary["isolation"]["checks"],
                })
                write_manifest()
    model.save_pretrained(str(run_dir / "adapter_final"))
    if fit:
        try:
            fit.finalize_completed()
        except Exception as error:
            manifest.update(status="failed", finished_utc=datetime.now(timezone.utc).isoformat(),
                            failure={"stage": "training_fit_finalize", "error": str(error)})
            write_manifest()
            raise SetupError(f"training-fit finalization failed: {error}") from error
    rss, peak = memory_gib()
    manifest.update(status="completed", finished_utc=datetime.now(timezone.utc).isoformat(),
                    total_seconds=round(time.time() - t_start, 1), memory_gib={"rss": rss, "peak": peak},
                    adapter=str((run_dir / "adapter_final").relative_to(PROJECT_DIR)))
    write_manifest()
    return run_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description="NIRVA LoRA fine-tuning.")
    parser.add_argument("--config", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="verify everything; do not load model weights")
    mode.add_argument("--probe", action="store_true", help="time one forward+backward pass; no update, no output")
    mode.add_argument("--train", action="store_true", help="run the experiment")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")

    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    try:
        pre = preflight(cfg)
    except (SetupError, FileNotFoundError) as error:
        print(f"PRE-FLIGHT FAILED: {error}\nNothing was trained or written.")
        return 1
    summary = {k: pre[k] for k in ("files", "counts", "leakage", "token_stats", "schedule")}
    print("PRE-FLIGHT PASSED")
    print(json.dumps(summary, indent=2))
    if args.dry_run:
        print("Dry run: model weights not loaded; nothing written.")
        return 0
    try:
        if args.probe:
            print(json.dumps(run_probe(cfg, pre), indent=2))
            print("Probe: no optimizer step; nothing written.")
        else:
            run_dir = run_train(cfg, pre, args.config)
            print(f"TRAINING COMPLETE: {run_dir}")
    except SetupError as error:
        print(f"FAILED: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
