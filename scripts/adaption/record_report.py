"""Publish measured local comparison metrics and verified export provenance to Replay."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from adaption import NotFoundError

from adaptive_data import sdk
from dataset import sha
from evaluate import HOLDOUT, export_rows, read_rows, score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--pack", type=Path)
    parser.add_argument("--export", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--enhanced", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--replace", action="store_true", help="Replace an existing recorded snapshot.")
    parser.add_argument("--credit-probe-id")
    parser.add_argument("--previous-available-credits", type=float)
    args = parser.parse_args()
    with sdk() as client:
        status = client.datasets.get_status(args.dataset_id)
        parent = client.datasets.get(args.dataset_id)
        try:
            job = client.datasets.get(args.run_id)
        except NotFoundError:
            job = None
        if ((job is None and parent.run_id != args.run_id)
                or (job is not None and (job.dataset_id != args.run_id or job.source_dataset_id != args.dataset_id))):
            raise SystemExit("Run provenance does not match the requested source dataset")
        quality = client.datasets.get_evaluation(args.dataset_id)
        available = (client.datasets.get_preprocessing_credits(args.credit_probe_id).available_credits
                     if args.credit_probe_id else None)
    mapping = (job or parent).configured_column_mapping
    report = {
        "dataset_id": args.dataset_id, "run_id": args.run_id, "status": status.status,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "observed_dataset_rows": status.row_count,
        "provider_quality_status": quality.status,
        "provider_quality": quality.quality.model_dump() if quality.quality else None,
        "configuration": [
            f"Prompt: {mapping.prompt}; context: {', '.join(mapping.context or [])}; completion: {mapping.completion}"
            if mapping else "Column mapping unavailable on this run.",
            "Recipe flags and settled credit consumption are not exposed in the read-only run metadata.",
        ],
    }
    if available is not None:
        report["credit_balance_observations"] = {"current": available, "before": args.previous_available_credits}
        report["configuration"].append(
            f"Available balance observed: {args.previous_available_credits:g} before submission, {available:g} now."
            if args.previous_available_credits is not None else f"Available balance observed: {available:g} credits."
        )
    if args.pack:
        pack = json.loads(args.pack.read_text(encoding="utf-8"))
        if pack["dataset_id"] != args.dataset_id or pack["run_id"] != args.run_id:
            raise SystemExit("Example pack does not match the inspected run")
        report["validation"] = pack["validation"]
        report["export_sha256"] = pack["export_sha256"]
        report["configuration"].append("Runtime uses only source-matched, review-approved adapted completions.")
        if args.export:
            if sha(args.export) != pack["export_sha256"]:
                raise SystemExit("Export does not match the reviewed pack")
            rows = list(export_rows(args.export))
            prompt_changes = sum(row.get("enhanced_prompt") != row.get("instruction") for row in rows
                                 if row.get("enhanced_prompt") is not None)
            completion_changes = sum(row.get("enhanced_completion") != row.get("output") for row in rows
                                     if row.get("enhanced_completion") is not None)
            report["configuration"].append(
                f"Export text differs from the upload in {prompt_changes}/{len(rows)} prompt fields "
                f"and {completion_changes}/{len(rows)} completion fields. This includes formatting changes."
            )
            report["provider_transformations"] = {"prompt_text_changes": prompt_changes,
                                                  "completion_text_changes": completion_changes}
    if args.baseline:
        gold = read_rows(HOLDOUT)
        report["holdout_sha256"] = sha(HOLDOUT)
        baseline = read_rows(args.baseline)
        models = {row["model"] for row in baseline}
        if len(models) != 1 or any(row["prompt"] != "runtime" or row["example_ids"] for row in baseline):
            raise SystemExit("Baseline must use the runtime prompt, one model and zero examples")
        report["model"] = models.pop()
        report["baseline"] = score(baseline, gold)
        if args.enhanced:
            if not args.pack or not pack["examples"]:
                raise SystemExit("Enhanced scores require a nonempty reviewed export")
            enhanced = read_rows(args.enhanced)
            if any(row["model"] != report["model"] or row["prompt"] != "runtime"
                   or row["example_version"] != sha(args.pack) for row in enhanced):
                raise SystemExit("Enhanced predictions must use the same runtime model and the inspected pack")
            if not any(row["example_ids"] for row in enhanced):
                raise SystemExit("No Adaption examples were used")
            report["enhanced"] = score(enhanced, gold)
            report["configuration"].append("Paired Ollama run: temperature 0, 2,400 maximum output tokens, JSON mode.")
    target = args.output.with_name(args.output.name + ".pending") if args.replace else args.output
    with target.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    if args.replace:
        target.replace(args.output)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
