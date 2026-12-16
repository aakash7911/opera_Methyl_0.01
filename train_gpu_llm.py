"""GPU / PyTorch LoRA / Full Fine-Tuning Trainer for Methyl's GitHub SFT corpus.

Run this on any GPU machine (Colab / Kaggle / Cloud A100/T4) once `training_corpus/sft_dataset.jsonl`
grows, to produce real multi-billion-parameter standalone LLM weights (Qwen/Gemma/Llama) in all languages + detailed coding:

    pip install torch transformers datasets peft trl accelerate
    python3 train_gpu_llm.py --base_model Qwen/Qwen2.5-3B-Instruct --dataset training_corpus/sft_dataset.jsonl
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune standalone Methyl LLM on GitHub clustered SFT JSONL")
    parser.add_argument("--base_model", default="Qwen/Qwen2.5-1.5B-Instruct")
    parser.add_argument("--dataset", default="training_corpus/sft_dataset.jsonl")
    parser.add_argument("--output_dir", default="methyl_gpu_model")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--batch_size", type=int, default=2)
    parser.add_argument("--lr", type=float, default=2e-4)
    args = parser.parse_args()

    from datasets import load_dataset  # type: ignore
    from peft import LoraConfig  # type: ignore
    from transformers import AutoModelForCausalLM, AutoTokenizer, TrainingArguments  # type: ignore
    from trl import SFTTrainer  # type: ignore

    ds_path = Path(args.dataset)
    if not ds_path.is_file():
        raise FileNotFoundError(f"Dataset not found: {ds_path}")

    dataset = load_dataset("json", data_files=str(ds_path), split="train")
    tokenizer = AutoTokenizer.from_pretrained(args.base_model, trust_remote_code=True)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(args.base_model, torch_dtype="auto", device_map="auto")
    lora = LoraConfig(
        r=16,
        lora_alpha=32,
        lora_dropout=0.05,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )

    def _format_chat(example):
        return {"text": tokenizer.apply_chat_template(example["messages"], tokenize=False)}

    formatted = dataset.map(_format_chat)
    t_args = TrainingArguments(
        output_dir=args.output_dir,
        num_train_epochs=args.epochs,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=4,
        learning_rate=args.lr,
        logging_steps=10,
        save_strategy="epoch",
        fp16=True,
    )
    trainer = SFTTrainer(
        model=model,
        args=t_args,
        train_dataset=formatted,
        peft_config=lora,
        dataset_text_field="text",
        max_seq_length=2048,
    )
    trainer.train()
    trainer.save_model(args.output_dir)
    tokenizer.save_pretrained(args.output_dir)
    print(f"Saved standalone Methyl LLM model to {args.output_dir}")


if __name__ == "__main__":
    main()
