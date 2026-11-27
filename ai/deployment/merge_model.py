# This is to merge the base model and the adapter


from pathlib import Path

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM,AutoTokenizer

PROJECT_ROOT =Path(__file__).resolve().parents[2]

BASE_MODEL=PROJECT_ROOT/"models"/"qwen2.5-0.5b-instruct"

ADAPTER=(
    PROJECT_ROOT
    / "models"
    / "experiments"
    / "exp2a"
    / "run-20261126T125449Z"
    / "adapter_final"
)

OUTPUT_DIR = (
    PROJECT_ROOT
    / "models"
    / "deployment"
    / "exp2a_epoch8"
    / "merged_hf"
)

def main():
    if not BASE_MODEL.is_dir():
        raise FileNotFoundError(f"Base model not found: {BASE_MODEL}")

    if not(ADAPTER/"adapter_model.safetensors").is_file():
        raise FileNotFoundError(f"Adapter weights not found :{ADAPTER}")

    if OUTPUT_DIR.exists() and any(OUTPUT_DIR.iterdir()):
        raise FileExistsError(
            f"Output directory is not empty :{OUTPUT_DIR}"
        )

    OUTPUT_DIR.mkdir(parents=True,exist_ok=True)

    print("Loading the base model....")

    model=AutoModelForCausalLM.from_pretrained(
        str(BASE_MODEL),
        torch_dtype=torch.float32,
        device_map="cpu",
        low_cpu_mem_usage=True,
        local_files_only=True,
    )

    print("Loading LoRA adapter.....")

    model=PeftModel.from_pretrained(
        model,
        str(ADAPTER),
        is_trainable=False,
        local_files_only=True,
    )

    print("Merging adapter into base model ....")

    merged_model=model.merge_and_unload()

    print("Loading tokenizer...")
    tokenizer=AutoTokenizer.from_pretrained(
        str(BASE_MODEL),
        local_files_only=True,
    )

    print("Saving the merged model....")


    merged_model.save_pretrained(
        str(OUTPUT_DIR),
        safe_serialization=True,
        max_shard_size="2GB",
    )

    tokenizer.save_pretrained(str(OUTPUT_DIR))

    print("\nMerge completed successfully.")
    print(f"Output: {OUTPUT_DIR}")



if __name__=="__main__":
    main()