"""Inspect the AutoScientist catalog and size a plan without creating a run."""

from datetime import datetime, timezone
from pathlib import Path
import argparse
import json

from adaption import APIStatusError

from adaptive_data import sdk


def inspect(dataset, probe):
    options = (
        "google/gemma-3-4b-it",
        "Qwen/Qwen3.5-4B",
        "meta-llama/Llama-3.2-3B-Instruct",
        "Qwen/Qwen3.5-0.8B",
        "Qwen/Qwen3-4B-Base",
    )
    with sdk() as client:
        raw = client.autoscientist.with_raw_response.list_models()
        catalog = raw.parse()
        status = client.datasets.get_status(dataset)
        quality = client.datasets.get_evaluation(dataset)
        quote = client.datasets.get_preprocessing_credits(probe)
        models = [{"id": item.id, "methods": item.methods, "training_types": item.training_types}
                  for item in catalog.models]
        plans = []
        for model in options:
            if model not in {item["id"] for item in models}:
                continue
            try:
                recommendation = client.autoscientist.recommend_hyperparams(
                    dataset_id=dataset, model=model, augmentation_domain_rows=max(0, 1000 - status.row_count),
                    augmentation_general_rows=0,
                )
                hyperparams = recommendation.hyperparams.model_dump(
                    include={"training_type", "n_epochs", "learning_rate", "batch_size", "lora_r"},
                )
                sizing_status = "returned"
            except APIStatusError as error:
                hyperparams, sizing_status = None, f"HTTP {error.status_code}"
            plans.append({
                "model": model, "recommended_hyperparams": hyperparams, "recommendation_status": sizing_status,
                "minimum_instruction_rows": 1000, "instruction_example_shape": {
                    "prompt": "instruction plus the authorized source text", "completion": "verified Extraction JSON",
                },
                "planned_training_method": "instruction", "proposed_training_type": "lora",
                "target_augmentation_rows_now": 0, "training_credits_quote": None, "training_minutes_quote": None,
            })
        return {
            "observed_at": datetime.now(timezone.utc).isoformat(), "http_status": raw.status_code,
            "dataset_id": dataset, "dataset_status": status.status, "dataset_rows": status.row_count,
            "provider_quality_status": quality.status, "available_credits": quote.available_credits,
            "catalog": models, "plans": plans, "launch_supported": False,
            "reason": "Requires at least 1,000 reviewed instruction rows. Recommendation does not quote training costs.",
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", default="4a22533f-69b6-4d52-bcea-9d593a3c7d66")
    parser.add_argument("--probe", default="45a5a31e-512d-4b5c-bfff-54ed75e2c2c6")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = inspect(args.dataset, args.probe)
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            json.dump(result, stream, indent=2)
            stream.write("\n")
    print(json.dumps({key: result[key] for key in (
        "http_status", "dataset_status", "dataset_rows", "available_credits", "catalog", "plans",
    )}, indent=2))
