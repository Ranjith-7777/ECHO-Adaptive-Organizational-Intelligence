"""Guarded Adaption SDK workflow. Run with --help for the individual steps."""

import argparse
import json
import os
from importlib.metadata import version
from pathlib import Path
from time import monotonic, sleep

from adaption import APIConnectionError, APIStatusError, Adaption
from dotenv import dotenv_values

from dataset import BLUEPRINT, COLUMN_MAPPING, OUTPUT, ROOT, prepare

API_URL = "https://api.prod.adaptionlabs.ai"
RECEIPT = OUTPUT / "upload-receipt.json"


def sdk():
    key = os.environ.get("ADAPTION_API_KEY") or dotenv_values(ROOT / ".env", interpolate=False).get("ADAPTION_API_KEY")
    if not key:
        raise SystemExit("Set ADAPTION_API_KEY in the process environment or the repository .env.")
    # Pin the host so an inherited base-URL setting cannot redirect the key.
    return Adaption(api_key=key, base_url=API_URL, timeout=45, max_retries=0)


def log(data):
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def receipt():
    if not RECEIPT.exists():
        raise SystemExit("Upload the prepared synthetic training split first.")
    return json.loads(RECEIPT.read_text(encoding="utf-8"))


def recipe(max_rows):
    return {
        "column_mapping": COLUMN_MAPPING,
        "training_type": "instruction_dataset",
        "recipe_specification": {"recipes": {
            "deduplication": True, "prompt_rephrase": False, "reasoning_traces": False,
        }},
        "brand_controls": {"blueprint": BLUEPRINT, "hallucination_mitigation": False},
        "job_specification": {"max_rows": max_rows},
    }


def estimate(client, dataset_id, settings):
    quote = client.datasets.adapt(dataset_id, estimate=True, **settings)
    if quote.estimate is not True or quote.run_id:
        raise SystemExit("Unexpected response to the estimate-only request. Inspect the Adaption dashboard.")
    return quote


def download(client, dataset_id, output):
    if output.exists():
        raise SystemExit("Choose a new export path.")
    partial = output.with_name(output.name + ".partial")
    if partial.exists():
        raise SystemExit("Choose an export path without a partial download.")
    client.datasets.download(dataset_id, file_format="jsonl").write_to_file(partial)
    partial.rename(output)
    log({"output": str(output), "bytes": output.stat().st_size})


def follow(client, dataset_id, run_id, output, timeout):
    end = monotonic() + timeout
    previous = None
    while monotonic() < end:
        status = client.datasets.get_status(dataset_id)
        details = client.datasets.get(dataset_id)
        if details.run_id != run_id:
            raise SystemExit("The dataset no longer reports the specified run; refusing to export a different run.")
        progress = status.progress.processed_rows if status.progress else None
        current = status.status, progress
        if current != previous:
            print(f"{run_id}: {status.status}, processed rows {progress}", flush=True)
            previous = current
        if status.status == "succeeded":
            download(client, dataset_id, output)
            return
        if status.status != "running" and status.status != "pending":
            code = status.error_data.code if status.error_data else None
            raise SystemExit(f"Existing run ended with {status.status}; provider error code: {code}.")
        sleep(min(20, max(0, end - monotonic())))
    raise SystemExit("The existing run has not finished within the monitoring window.")


def remote(client, args):
    command = args.command
    if command == "check":
        raw = client.datasets.with_raw_response.list(limit=1)
        log({"authenticated_http": raw.status_code, "sdk": version("adaption")})
        return
    if command == "upload":
        manifest = prepare()
        if RECEIPT.exists():
            previous = receipt()
            if previous["training_sha256"] != manifest["training_sha256"]:
                raise SystemExit("Local training data changed. Archive the prior receipt before making a new upload.")
            log({"reused_receipt": True, **previous})
            return
        uploaded = client.datasets.upload_file(OUTPUT / "train.jsonl",
                                               name=f"ECHO synthetic extraction {manifest['training_sha256'][:10]}")
        result = {"dataset_id": uploaded.dataset_id, "training_sha256": manifest["training_sha256"],
                  "training_rows": manifest["training"]["rows"]}
        RECEIPT.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        log(result)
        return
    dataset_id = getattr(args, "dataset_id", None) or receipt()["dataset_id"]
    if command == "status":
        result = client.datasets.get_status(dataset_id)
        details = client.datasets.get(dataset_id)
        log({"status": result.status, "row_count": result.row_count, "dataset_id": result.dataset_id,
             "run_id": details.run_id, "source_dataset_id": details.source_dataset_id,
             "column_mapping": details.configured_column_mapping.model_dump() if details.configured_column_mapping else None,
             "progress": result.progress.model_dump() if result.progress else None})
    elif command == "credits":
        result = client.datasets.get_preprocessing_credits(dataset_id)
        log({"available_credits": result.available_credits, "document_extraction_cost": result.extraction_cost,
             "estimate_is_final": result.is_final})
    elif command in {"estimate", "adapt"}:
        prior = receipt()
        if dataset_id != prior["dataset_id"]:
            raise SystemExit("Estimate and launch are limited to the local synthetic upload receipt.")
        status = client.datasets.get_status(dataset_id)
        if not status.row_count or status.row_count != prior["training_rows"]:
            raise SystemExit("Ingestion must finish with the expected number of training rows.")
        if command == "adapt" and status.status != "awaiting_input":
            raise SystemExit("Launch requires an uploaded dataset awaiting first adaptation.")
        settings = recipe(prior["training_rows"])
        quote = estimate(client, dataset_id, settings)
        log({"estimate_only": True, "estimated_credits": quote.estimated_credits_consumed,
             "estimated_minutes": quote.estimated_minutes})
        if command == "adapt":
            if quote.estimated_credits_consumed > args.max_credits:
                raise SystemExit("Current estimate exceeds the approved credit ceiling.")
            run = client.datasets.adapt(dataset_id, estimate=False, **settings)
            log({"run_id": run.run_id, "dataset_id": dataset_id})
    elif command == "quality":
        result = client.datasets.get_evaluation(dataset_id)
        log({"status": result.status, "quality": result.quality.model_dump() if result.quality else None})
    elif command == "export":
        status = client.datasets.get_status(dataset_id)
        if status.status != "succeeded":
            raise SystemExit(f"Export requires a completed adaptation. Current status: {status.status}.")
        download(client, dataset_id, args.output)
    elif command == "follow":
        follow(client, dataset_id, args.run_id, args.output, args.timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "check", "upload"):
        commands.add_parser(name)
    for name in ("status", "credits", "estimate", "adapt", "quality", "export", "follow"):
        command = commands.add_parser(name)
        command.add_argument("--dataset-id")
        if name == "adapt":
            command.add_argument("--approve", required=True, action="store_true", help="Confirm external spend")
            command.add_argument("--max-credits", required=True, type=float)
        if name in {"export", "follow"}:
            command.add_argument("--output", required=True, type=Path)
        if name == "follow":
            command.add_argument("--run-id", required=True)
            command.add_argument("--timeout", type=float, default=900)
    args = parser.parse_args()
    if args.command == "prepare":
        log(prepare())
        return
    if args.command == "adapt":
        from math import isfinite

        if not isfinite(args.max_credits) or args.max_credits < 0:
            parser.error("--max-credits must be a finite nonnegative number")
    try:
        with sdk() as client:
            remote(client, args)
    except APIStatusError as error:
        # Never dump request objects, signed URLs, headers or API error bodies.
        raise SystemExit(f"Adaption {args.command} returned HTTP {error.status_code}.") from None
    except APIConnectionError as error:
        raise SystemExit(f"Adaption {args.command} connection failed ({type(error).__name__}).") from None
    except Exception as error:
        raise SystemExit(f"Adaption {args.command} failed ({type(error).__name__}).") from None


if __name__ == "__main__":
    main()
