"""Prepare or explicitly authorize one ECHO-1K AutoScientist experiment."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path

from adaption import APIConnectionError, APIStatusError

from adaptive_data import sdk
from dataset import json_line, sha
from echo1k_eval import BUNDLE, FROZEN, checkpoint_sha

CONFIG = {
    "model": "Qwen/Qwen3-4B-Base",
    "training_method": "instruction",
    "data_format": "instruction",
    "column_mapping": {"prompt": "prompt", "completion": "completion"},
    "hyperparams": {"training_type": "lora", "lora_r": 16, "lora_alpha": 32, "n_epochs": 1,
                    "learning_rate": 0.00005, "batch_size": "max", "train_on_inputs": False},
    "max_iterations": 1,
    "augmentation_domain_rows": 0,
    "augmentation_general_rows": 0,
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_new(path, data):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(data, indent=2) + "\n")


def plan(bundle):
    frozen = read_json(FROZEN)
    artifact = bundle / "train.instruction.jsonl"
    fingerprint = sha(artifact)
    if fingerprint != frozen["training_artifact_sha256"]:
        raise ValueError("Training artifact differs from the committed synthetic training split.")
    return {"training_sha256": fingerprint, "training_rows": frozen["splits"]["train"]["rows"],
            "config_sha256": sha256(json_line(CONFIG).encode()).hexdigest(), "config": CONFIG}


def authorize(quote, details, ceiling, now):
    binding = ("dataset_id", "training_sha256", "config_sha256")
    if any(quote.get(key) != details[key] for key in binding):
        raise ValueError("Quote must match the dataset, training bytes and AutoScientist configuration.")
    price = quote.get("quoted_credits")
    if type(price) is not int or price <= 0 or price > ceiling:
        raise ValueError("The quoted credits must be positive and within the approved maximum.")
    reference = quote.get("provider_quote_reference")
    expiry = datetime.fromisoformat(quote["expires_at"])
    if not isinstance(reference, str) or not reference.strip() or expiry.tzinfo is None or expiry <= now:
        raise ValueError("An unexpired provider quote reference is required.")
    return price


def upload(args, details):
    if not args.approve_upload or args.sha256 != details["training_sha256"]:
        raise ValueError("Explicit approval of the frozen synthetic training hash is required.")
    receipt = args.bundle / "upload-receipt.json"
    if receipt.exists():
        previous = read_json(receipt)
        if previous["training_sha256"] != details["training_sha256"]:
            raise ValueError("The existing receipt does not match this training file.")
        return previous
    with sdk() as client:
        write_new(args.bundle / "upload-attempt.json", {"training_sha256": args.sha256})
        response = client.datasets.upload_file(
            args.bundle / "train.instruction.jsonl", name=f"ECHO-1K {args.sha256[:12]}",
            processing_mode="raw", column_mapping=CONFIG["column_mapping"],
        )
    result = {**details, "dataset_id": response.dataset_id}
    write_new(receipt, result)
    return result


def launch(args, details):
    if not args.approve_training or not args.ack_no_provider_cap or args.max_credits <= 0:
        raise ValueError("Explicit launch approval, a positive approved credit limit, and cap acknowledgement are required.")
    upload_receipt = read_json(args.bundle / "upload-receipt.json")
    if upload_receipt.get("training_sha256") != details["training_sha256"]:
        raise ValueError("The upload receipt does not match the frozen training file.")
    details = {**details, "dataset_id": upload_receipt["dataset_id"]}
    quote = read_json(args.quote)
    price = authorize(quote, details, args.max_credits, datetime.now(timezone.utc))
    key = sha256(json_line(details).encode()).hexdigest()
    receipt = args.bundle / "training-receipt.json"
    if receipt.exists():
        previous = read_json(receipt)
        if previous["idempotency_key"] != key:
            raise ValueError("A different training launch already has a receipt in this directory.")
        return previous
    with sdk() as client:
        status = client.datasets.get_status(details["dataset_id"])
        if status.status != "succeeded" or status.row_count != details["training_rows"]:
            raise ValueError("Remote raw dataset must be ready and contain exactly the frozen training row count.")
        result = {**details, "idempotency_key": key, "quoted_credits": price,
                  "provider_quote_reference": quote["provider_quote_reference"],
                  "approved_max_credits": args.max_credits}
        write_new(args.bundle / "training-attempt.json", result)
        response = client.autoscientist.create(dataset_id=details["dataset_id"], idempotency_key=key, **CONFIG)
        result.update(experiment_id=response.id, status=response.status)
        write_new(receipt, result)
        return result


def existing_run(client, bundle):
    receipt = read_json(bundle / "training-receipt.json")
    run = client.autoscientist.get(receipt["experiment_id"])
    if run.dataset_id != receipt["dataset_id"] or run.model != CONFIG["model"]:
        raise ValueError("The provider run does not match the recorded training experiment.")
    return receipt, run


def status(args, details):
    uploaded = read_json(args.bundle / "upload-receipt.json")
    if uploaded["training_sha256"] != details["training_sha256"]:
        raise ValueError("The upload receipt does not match the frozen training file.")
    with sdk() as client:
        dataset = client.datasets.get_status(uploaded["dataset_id"])
        result = {"dataset_id": uploaded["dataset_id"], "dataset_status": dataset.status,
                  "rows": dataset.row_count}
        if (args.bundle / "training-receipt.json").exists():
            _, run = existing_run(client, args.bundle)
            result.update(experiment_id=run.id, status=run.status, download_available=run.download_available,
                          best_hyperparams=run.best_hyperparams.model_dump() if run.best_hyperparams else None)
        return result


def download(args):
    destination = args.archive
    partial = destination.with_name(destination.name + ".partial")
    checkpoint_receipt = args.bundle / "checkpoint-receipt.json"
    if destination.exists() or partial.exists() or checkpoint_receipt.exists():
        raise ValueError("Reconcile the existing checkpoint files before downloading again.")
    with sdk() as client:
        receipt, run = existing_run(client, args.bundle)
        if run.status != "succeeded" or not run.download_available:
            raise ValueError("The matching provider run has no downloadable successful checkpoint.")
        with client.autoscientist.with_streaming_response.download(run.id) as response:
            with partial.open("xb") as stream:
                for chunk in response.iter_bytes():
                    stream.write(chunk)
    result = {key: receipt[key] for key in ("experiment_id", "dataset_id", "training_sha256", "config_sha256")}
    result.update(model=run.model, checkpoint_sha256=checkpoint_sha(partial))
    partial.rename(destination)
    write_new(checkpoint_receipt, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("plan")
    commands.add_parser("status")
    downloader = commands.add_parser("download")
    downloader.add_argument("--archive", type=Path, required=True)
    uploader = commands.add_parser("upload")
    uploader.add_argument("--approve-upload", action="store_true")
    uploader.add_argument("--sha256", required=True)
    launcher = commands.add_parser("launch")
    launcher.add_argument("--approve-training", action="store_true")
    launcher.add_argument("--ack-no-provider-cap", action="store_true")
    launcher.add_argument("--max-credits", required=True, type=int)
    launcher.add_argument("--quote", required=True, type=Path)
    args = parser.parse_args()
    try:
        details = plan(args.bundle)
        result = {"plan": lambda: details, "upload": lambda: upload(args, details),
                  "launch": lambda: launch(args, details), "status": lambda: status(args, details),
                  "download": lambda: download(args)}[args.command]()
    except (APIStatusError, APIConnectionError) as error:
        response_status = getattr(error, "status_code", "connection failure")
        raise SystemExit(
            f"Adaption request ended with {response_status}. "
            "Reconcile any attempt file in Adaption before retrying."
        )
    except (ValueError, KeyError, OSError) as error:
        raise SystemExit(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
