"""
Offline training scaffold for Donut/LayoutLM style models.
Assumes:
- TRANSFORMERS_OFFLINE=1, HF_HUB_OFFLINE=1 set in environment
- Local model weights available in ./models/{model_name}
- Local datasets in ./data/labels/datasets
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Any


def prepare_environment():
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


def train_extractor(config: Dict[str, Any]):
    """Pseudo-scaffold for offline fine-tuning. Replace TODOs with your pipeline."""
    prepare_environment()
    model_cfg = config.get("models", {}).get("extraction", {})
    model_name = model_cfg.get("model_name", "donut-base")
    model_path = Path("models") / model_name.replace("/", "__")
    dataset_path = Path("data/labels/datasets")

    if not model_path.exists():
        raise FileNotFoundError(
            f"Local model weights not found at {model_path}. Place model files there."
        )
    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Local datasets not found at {dataset_path}. Prepare labeled data offline."
        )

    # TODO: Load tokenizer, model, and datasets from local paths only
    # Example (commented to avoid importing transformers here):
    # from transformers import AutoTokenizer, AutoModelForSeq2SeqLM, Trainer, TrainingArguments
    # tokenizer = AutoTokenizer.from_pretrained(model_path)
    # model = AutoModelForSeq2SeqLM.from_pretrained(model_path)
    # train_dataset = load_your_local_dataset(dataset_path / "train.jsonl")
    # eval_dataset = load_your_local_dataset(dataset_path / "eval.jsonl")
    # args = TrainingArguments(output_dir=str(model_path / "finetuned"), ...)
    # trainer = Trainer(model=model, args=args, train_dataset=train_dataset, eval_dataset=eval_dataset)
    # trainer.train()

    return {
        "status": "scaffold_ready",
        "model_path": str(model_path),
        "dataset_path": str(dataset_path),
    }
