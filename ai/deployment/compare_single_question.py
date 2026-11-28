
import sys
import json
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

ROOT = Path(__file__).resolve().parents[2]

BASE = ROOT / "models" / "qwen2.5-0.5b-instruct"
MERGED = ROOT / "models" / "deployment" / "exp2a_epoch8" / "merged_hf"
CONFIG = ROOT / "ai" / "experiments" / "exp2a" / "eval_v2_config.json"

QUESTION = "What is Dandeli known for? Give a short answer."

sys.path.insert(0, str(ROOT / "ai" / "evaluation"))
sys.path.insert(0, str(ROOT / "ai" / "training"))

import evaluate_v2 as evaluator

with open(CONFIG, "r", encoding="utf-8") as f:
    config = json.load(f)

settings = evaluator.generation_settings(config)
generation_config = evaluator.generation_config(settings)

tokenizer = AutoTokenizer.from_pretrained(
    str(BASE),
    local_files_only=True,
)

model = AutoModelForCausalLM.from_pretrained(
    str(MERGED),
    torch_dtype=torch.float32,
    device_map="cpu",
    local_files_only=True,
)

model.eval()
model.generation_config = generation_config

prompt = evaluator.build_prompt(tokenizer, QUESTION)
inputs = tokenizer(
    prompt,
    return_tensors="pt",
    add_special_tokens=False,
)

print("\n--- HUGGING FACE MERGED MODEL ---")
print("Question:", QUESTION)

with torch.inference_mode():
    output = model.generate(**inputs)

new_tokens = output[0][inputs["input_ids"].shape[1]:]
answer = tokenizer.decode(new_tokens, skip_special_tokens=True)

print("\nAnswer:")
print(answer)
print("\nGenerated tokens:", len(new_tokens))
