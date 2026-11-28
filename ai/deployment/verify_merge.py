from pathlib import Path
import sys
import json
import gc

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM,AutoTokenizer

PROJECT_ROOT = Path(__file__).resolve().parents[2]

BASE_MODEL = PROJECT_ROOT / "models" / "qwen2.5-0.5b-instruct"

ADAPTER = (
    PROJECT_ROOT
    / "models"
    / "experiments"
    / "exp2a"
    / "run-20261126T125449Z"
    / "checkpoints"
    / "epoch-8"
)

MERGED_MODEL = (
    PROJECT_ROOT
    / "models"
    / "deployment"
    / "exp2a_epoch8"
    / "merged_hf"
)


QUESTIONS_FILE = PROJECT_ROOT / "data" / "nirva_eval_v2.json"

REPORT_FILE = (
    PROJECT_ROOT
    / "models"
    / "deployment"
    / "exp2a_epoch8"
    / "merge_parity_report.json"
)


def load_questions():
    with open(QUESTIONS_FILE,"r",encoding="utf-8")as file:
        questions=json.load(file)

        if len(questions)!=11:
            raise ValueError(
                f"Expected 11 evaluation question,found {len(questions)}"
            )

        print(f"Loaded {len(questions)}evaluation questions")

        return questions



EVAL_CONFIG = PROJECT_ROOT / "ai" / "experiments" / "exp2a" / "eval_v2_config.json"


# loaded the evaluator,question and the transformer from the eval config file path mentioned above
def load_generation_settings():
    with open(EVAL_CONFIG, "r", encoding="utf-8") as file:
        config = json.load(file)

    sys.path.insert(
        0,str(PROJECT_ROOT/"ai"/"evaluation")
    )

    sys.path.insert(
    0, str(PROJECT_ROOT / "ai" / "training")
)

    import evaluate_v2 as evaluator

    settings=evaluator.generation_settings(config)
    generation_config=evaluator.generation_config(settings)
    print("Evaluation generation settings loaded.")
    return evaluator,settings,generation_config


#loading the tokenizer wrt base model
def load_tokenizer():
    print("Loading tokenizer..")

    tokenizer=AutoTokenizer.from_pretrained(
        str(BASE_MODEL),
        local_files_only=True,
    )

    print("Tokenizer loaded successfully")

    return tokenizer


#loading original LoRA model

def load_adapter_model(generation_config):
    print("\n Loading original base model...")

    model=AutoModelForCausalLM.from_pretrained(
        str(BASE_MODEL),
        torch_dtype=torch.float32,
        device_map="cpu",
        low_cpu_mem_usage=True,
        local_files_only=True,
    )

    print("Applying Epoch 8 lora adapter")

    model=PeftModel.from_pretrained(
        model,
        str(ADAPTER),
        is_trainable=False,
        local_files_only=True,
    )

    model.eval()
    model.generation_config=generation_config

    return model



def load_merged_model(generation_config):
    print("\nLoading merged model...")

    model = AutoModelForCausalLM.from_pretrained(
        str(MERGED_MODEL),
        torch_dtype=torch.float32,
        device_map="cpu",
        low_cpu_mem_usage=True,
        local_files_only=True,
    )

    model.eval()
    model.generation_config = generation_config

    print("Merged model loaded successfully.")

    return model


#inference

def generate_answers(evaluator,model,tokenizer,questions,settings,label):
    answers=evaluator.generate(
        model=model,
        tokenizer=tokenizer,
        questions=questions,
        settings=settings,
        label=label
    )

    return answers


def compare_answers(original_answers, merged_answers):
    if len(original_answers) != len(merged_answers):
        raise ValueError("The models generated different numbers of answers.")

    if len(original_answers) != 11:
        raise ValueError("Expected exactly 11 answers from each model.")
    mismatches = []

    for original, merged in zip(original_answers, merged_answers):
        if original["id"] != merged["id"]:
            raise ValueError("Question IDs do not match.")

        if original["answer"] != merged["answer"]:
            mismatches.append({
                "id": original["id"],
                "question": original["question"],
                "original_answer": original["answer"],
                "merged_answer": merged["answer"],
            })

    if [a["id"] for a in original_answers] != [
        a["id"] for a in merged_answers
    ]:
        raise ValueError("Question ordering does not match.")
    return {
        "total_questions": len(original_answers),
        "matching_answers": len(original_answers) - len(mismatches),
        "mismatched_answers": len(mismatches),
        "all_answers_match": len(mismatches) == 0,
        "mismatches": mismatches,
    }



def save_report(evaluator, original_answers, merged_answers, comparison):
    report = {
        "verification": "LoRA merge parity",
        "original_adapter": str(ADAPTER),
        "merged_model": str(MERGED_MODEL),
        "total_questions": comparison["total_questions"],
        "matching_answers": comparison["matching_answers"],
        "mismatched_answers": comparison["mismatched_answers"],
        "all_answers_match": comparison["all_answers_match"],
        "original_answer_digest": evaluator.answers_digest(original_answers),
        "merged_answer_digest": evaluator.answers_digest(merged_answers),
        "mismatches": comparison["mismatches"],
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=4, ensure_ascii=False)

    print(f"\nVerification report saved: {REPORT_FILE}")
    print(
        f"Matching answers: {comparison['matching_answers']}"
        f"/{comparison['total_questions']}"
    )
    print(f"Mismatches: {comparison['mismatched_answers']}")



def main():
    print("===================================")
    print(" NIRVA MERGED MODEL VERIFICATION")
    print("===================================")

    torch.manual_seed(42)

    # 1. Load evaluation data and settings
    questions = load_questions()

    evaluator, settings, generation_config = (
        load_generation_settings()
    )

    # 2. Load tokenizer
    tokenizer = load_tokenizer()

    # 3. Run original LoRA model
    original_model = load_adapter_model(generation_config)

    original_answers = generate_answers(
        evaluator,
        original_model,
        tokenizer,
        questions,
        settings,
        "ORIGINAL_LORA",
    )

    # 4. Release memory
    del original_model
    gc.collect()

    # 5. Run merged model
    merged_model = load_merged_model(generation_config)

    merged_answers = generate_answers(
        evaluator,
        merged_model,
        tokenizer,
        questions,
        settings,
        "MERGED",
    )

    # 6. Release memory
    del merged_model
    gc.collect()

    # 7. Compare outputs
    comparison = compare_answers(
        original_answers,
        merged_answers,
    )

    # 8. Save verification report
    save_report(
        evaluator,
        original_answers,
        merged_answers,
        comparison,
    )

    print("\nVerification completed.")


if __name__ == "__main__":
    main()
