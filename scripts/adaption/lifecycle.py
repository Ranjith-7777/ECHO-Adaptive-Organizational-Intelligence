"""Version candidate datasets and require separate approvals for remote operations."""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from adaption import APIConnectionError, APIStatusError

from adaptive_data import download, estimate, recipe, sdk
from benchmark_adaptive import independent
from corpus import HOLDOUT, TRAIN
from dataset import INSTRUCTION, OUTPUT, build_rows, json_line, sha, validate
from app.adaption_examples import load_examples, read_artifact
from app.evidence import normalize
from app.promotion import passes

VERSIONS = OUTPUT / "versions"


def version_candidates(rows):
    reserved = {normalize(row["input"]).casefold() for row in independent()}
    reserved.update(normalize(row[2]).casefold() for row in HOLDOUT)
    by_source = {}
    for item in rows:
        source = normalize(item["input"]).casefold()
        if not source or any(source in item or item in source for item in reserved):
            raise ValueError("Training cannot contain evaluation or development sources")
        row = {key: item[key] for key in ("mechanism", "input", "output")}
        if row["mechanism"].casefold() not in {"antibody", "rewind", "butterfly", "bridge", "blindspot"}:
            raise ValueError("Unknown mechanism")
        row["mechanism"] = row["mechanism"].casefold()
        row["instruction"] = INSTRUCTION
        row["output"] = json_line(json.loads(row["output"]))
        if source in by_source and by_source[source]["output"] != row["output"]:
            raise ValueError("The same source has conflicting corrections; adjudicate first")
        if source not in by_source or json_line(row) < json_line(by_source[source]):
            by_source[source] = row
    if not by_source:
        raise ValueError("Cannot version an empty dataset")
    prepared = [dict(row, example_id=f"candidate-{index:03}") for index, row in enumerate(
        (by_source[key] for key in sorted(by_source)), 1)]
    validate(prepared)
    payload = "".join(json_line(row) + "\n" for row in prepared).encode("utf-8")
    return payload, sha256(payload).hexdigest(), len(prepared)


def exclusive_json(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.write("\n")


def prepare(path):
    rows = list(build_rows(TRAIN, "train")) if path is None else json.loads(path.read_text(encoding="utf-8"))
    data, digest, count = version_candidates(rows)
    VERSIONS.mkdir(parents=True, exist_ok=True)
    output = VERSIONS / f"{digest}.jsonl"
    if not output.exists():
        with output.open("xb") as stream:
            stream.write(data)
    manifest = output.with_suffix(".local.json")
    if path is None and not manifest.exists():
        exclusive_json(manifest, {"synthetic": True})
    return {"version": digest, "rows": count, "path": str(output), "synthetic": path is None}


def version_file(digest):
    if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
        raise ValueError("Provide the full version SHA-256")
    path = VERSIONS / (digest + ".jsonl")
    if not path.exists() or sha(path) != digest:
        raise ValueError("Prepared dataset is missing or has been modified")
    return path


def snapshot(output):
    versions = []
    for path in sorted(VERSIONS.glob("*.jsonl")):
        version_file(path.stem)
        meta, _ = read_artifact(path.with_suffix(".local.json"))
        if meta.get("synthetic") is not True:
            continue  # Dashboard artifacts are shared across organizations.
        receipt, _ = read_artifact(path.with_suffix(".receipt.json"))
        run, _ = read_artifact(path.with_suffix(".run.json"))
        exported, _ = read_artifact(path.with_suffix(".export.json"))
        versions.append({
            "version": path.stem, "rows": len(path.read_text(encoding="utf-8").splitlines()),
            "status": "exported" if exported else "submitted" if run else "uploaded" if receipt else "prepared locally",
            "dataset_id": receipt.get("dataset_id"), "run_id": run.get("run_id"),
            "estimated_credits": run.get("estimated_credits"),
        })
    result = {"observed_at": datetime.now(timezone.utc).isoformat(), "versions": versions}
    exclusive_json(output, result)
    return result


def prepare_training(version, output):
    rows = [json.loads(line) for line in version_file(version).read_text(encoding="utf-8").splitlines()]
    validate(rows)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        for row in rows:
            prompt = row["instruction"] + "\nSource document:\n" + row["input"]
            stream.write(json_line({"prompt": prompt, "completion": row["output"]}) + "\n")
    return {"path": str(output), "rows": len(rows), "minimum_instruction_rows": 1000,
            "eligible_by_row_count": len(rows) >= 1000, "sha256": sha(output)}


def remote(args):
    path = version_file(args.version)
    receipt = path.with_suffix(".receipt.json")
    launch_lock = path.with_suffix(".launch-lock.json")
    launch_receipt = path.with_suffix(".run.json")
    with sdk() as client:
        if args.command == "upload":
            if receipt.exists():
                return json.loads(receipt.read_text(encoding="utf-8"))
            # Reserve the local upload before the network call. On ambiguous failure reconcile manually.
            exclusive_json(path.with_suffix(".upload-lock.json"), {"version": args.version})
            result = client.datasets.upload_file(path, name=f"ECHO learning version {args.version[:12]}")
            info = {"version": args.version, "dataset_id": result.dataset_id,
                    "uploaded_at": datetime.now(timezone.utc).isoformat()}
            exclusive_json(receipt, info)
            return info
        dataset_id = json.loads(receipt.read_text(encoding="utf-8"))["dataset_id"]
        status = client.datasets.get_status(dataset_id)
        if args.command == "export":
            launched = json.loads(launch_receipt.read_text(encoding="utf-8"))
            if status.status != "succeeded" or client.datasets.get(dataset_id).run_id != launched["run_id"]:
                raise ValueError("Export requires the succeeded version's matching run")
            download(client, dataset_id, args.output)
            export = {"version": args.version, "dataset_id": dataset_id, "run_id": launched["run_id"],
                      "sha256": sha(args.output)}
            if not path.with_suffix(".export.json").exists():
                exclusive_json(path.with_suffix(".export.json"), export)
            return export
        if status.status != "awaiting_input" or status.row_count != len(path.read_text(encoding="utf-8").splitlines()):
            raise ValueError("Wait for matching ingestion; do not relaunch an existing job")
        options = recipe(status.row_count)
        quote = estimate(client, dataset_id, options)
        info = {"dataset_id": dataset_id, "estimated_credits": quote.estimated_credits_consumed,
                "estimated_minutes": quote.estimated_minutes}
        if args.command == "estimate":
            return info
        if not isfinite(args.max_credits) or not 0 <= quote.estimated_credits_consumed <= args.max_credits:
            raise ValueError("The quote exceeds the explicitly approved credit ceiling")
        exclusive_json(launch_lock, {**info, "version": args.version})
        run = client.datasets.adapt(dataset_id, estimate=False, **options)
        if not run.run_id:
            raise ValueError("Adaption returned no run ID; reconcile the launch lock before retrying")
        result = {**info, "run_id": run.run_id, "configuration": options}
        exclusive_json(launch_receipt, result)
        return result


def decide(pack, evaluation, output, *, promote, reason):
    if len(reason.strip()) < 5:
        raise ValueError("Record the reason for the decision")
    report, report_hash = read_artifact(evaluation)
    examples, pack_hash = load_examples(pack)
    if promote and (not examples or not passes(report) or report.get("pack_sha256") != pack_hash):
        raise ValueError("Promotion refused: missing pack provenance or held-out regression")
    manifest = {"decision": "promoted" if promote else "rejected", "reason": reason.strip(),
                "version": pack_hash[:16], "pack": str(pack.resolve()), "report": str(evaluation.resolve()),
                "pack_sha256": pack_hash, "report_sha256": report_hash, "model": report.get("model"),
                "decided_at": datetime.now(timezone.utc).isoformat()}
    if not promote or pack_hash:
        exclusive_json(output, manifest)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("--reviewed", type=Path)
    commands.add_parser("snapshot").add_argument("--output", type=Path, required=True)
    training = commands.add_parser("prepare-training")
    training.add_argument("version")
    training.add_argument("--output", type=Path, required=True)
    for name in ("upload", "estimate", "launch", "export"):
        command = commands.add_parser(name)
        command.add_argument("version")
        if name == "upload":
            command.add_argument("--approve-upload", action="store_true", required=True)
        if name == "launch":
            command.add_argument("--approve-spend", action="store_true", required=True)
            command.add_argument("--max-credits", required=True, type=float)
        if name == "export":
            command.add_argument("--output", type=Path, required=True)
    for name in ("promote", "reject"):
        command = commands.add_parser(name)
        command.add_argument("--pack", type=Path, required=True)
        command.add_argument("--evaluation", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
        command.add_argument("--reason", required=True)
        if name == "promote":
            command.add_argument("--approve-promotion", action="store_true", required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            result = prepare(args.reviewed)
        elif args.command == "snapshot":
            result = snapshot(args.output)
        elif args.command == "prepare-training":
            result = prepare_training(args.version, args.output)
        elif args.command in {"promote", "reject"}:
            result = decide(args.pack, args.evaluation, args.output, promote=args.command == "promote", reason=args.reason)
        else:
            result = remote(args)
    except APIStatusError as error:
        raise SystemExit(f"Adaption returned HTTP {error.status_code}; reconcile any recorded locks without retrying.") from None
    except APIConnectionError:
        raise SystemExit("Adaption connection failed. Reconcile any recorded locks before trying again.") from None
    except (ValueError, OSError) as error:
        raise SystemExit(str(error)) from None
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
