"""Validate adapted data and compare extraction on the sealed local holdout."""

import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from statistics import median
import tarfile
from time import perf_counter

from pydantic import ValidationError

from dataset import OUTPUT, inspect_output, json_line, read_rows, sha, validate
from app.adaption_examples import load_examples
from app.generation import (Extraction, PROVIDER_ERRORS, canonical_premise, extraction_input,
                            structured_prompt, supports_number)
from app.providers import OpenAICompatibleProvider

HOLDOUT = OUTPUT / "holdout.local.jsonl"
MAX_EXPORT_BYTES = 32 * 1024 * 1024


def export_rows(path):
    if tarfile.is_tarfile(path):
        with tarfile.open(path) as archive:
            members = [entry for entry in archive if entry.isfile() and entry.name.lower().endswith(".jsonl")]
            if not members or sum(entry.size for entry in members) > MAX_EXPORT_BYTES:
                raise ValueError("Expected a JSONL archive under 32 MiB")
            for entry in members:
                with archive.extractfile(entry) as stream:
                    yield from (json.loads(line) for line in stream if line.strip())
    else:
        with path.open("rb") as stream:
            compressed = stream.read(2) == b"\x1f\x8b"
        opener = gzip.open if compressed else open
        with opener(path, "rb") as stream:
            data = stream.read(MAX_EXPORT_BYTES + 1)
        if len(data) > MAX_EXPORT_BYTES:
            raise ValueError("Expected JSONL under 32 MiB")
        yield from (json.loads(line) for line in data.splitlines() if line.strip())


def validate_export(path, source_column, output_column):
    rows = []
    trusted = {row["input"] for row in read_rows(OUTPUT / "train.jsonl")}
    for index, record in enumerate(export_rows(path), 1):
        source = record.get(source_column)
        completion = record.get(output_column)
        if source not in trusted:
            raise ValueError(f"Export row {index}: source differs from all approved training sources")
        if isinstance(completion, dict):
            completion = json_line(completion)
        if not isinstance(completion, str):
            raise ValueError(f"Export row {index}: expected a completion in column {output_column}")
        rows.append({"example_id": f"export-{index}", "mechanism": "export", "input": source, "output": completion})
    if not rows:
        raise ValueError("No export rows found")
    return validate(rows)


def signatures(output, source):
    """Critical fields only. Compare canonical premises and exact evidence substrings."""
    points = set()
    premises = set()
    fields = ("failure_mechanism", "solution_mechanism", "operating_context", "actions", "decisions",
              "dependencies", "preconditions", "requirements")
    for field in fields:
        value = getattr(output, field)
        for fact in value if isinstance(value, list) else [value] if value else []:
            quote = fact.evidence_span
            # Use source offsets to distinguish identical text from a fabricated span.
            points.add((field, getattr(fact, "role", None), source.find(quote), quote))
    for item in output.premises:
        canonical = canonical_premise(item)
        signature = canonical if canonical is not None else (item.key, item.value, item.unit)
        value_type = "boolean" if isinstance(signature[1], bool) else "number"
        supported = canonical is not None and item.evidence_span in source and supports_number(item)
        premises.add((signature[0], value_type, signature[1], signature[2], supported))
        points.add(("premises", signature[0], source.find(item.evidence_span), item.evidence_span))
    return points, premises


def tally(counter, actual, expected):
    counter["tp"] += len(actual & expected)
    counter["fp"] += len(actual - expected)
    counter["fn"] += len(expected - actual)


def rates(count):
    tp, fp, fn = (count[key] for key in ("tp", "fp", "fn"))
    return {"tp": tp, "fp": fp, "fn": fn, "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}


def score(predictions, gold):
    labels = {row["example_id"]: row for row in gold}
    if len(predictions) != len(gold) or {row["example_id"] for row in predictions} != set(labels):
        raise ValueError("Prediction file must contain exactly one row for each holdout example_id")
    schema = grounded = canonical = empty_correct = negatives = 0
    points, premises = Counter(), Counter()
    mechanisms = defaultdict(Counter)
    for prediction in predictions:
        expected = labels[prediction["example_id"]]
        source = expected["input"]
        gold_extraction = Extraction.model_validate_json(expected["output"])
        expected_points, expected_premises = signatures(gold_extraction, source)
        negative = json.loads(expected["output"]) == {}
        negatives += negative
        actual_points, actual_premises = set(), set()
        try:
            result, quotes_ok, canon_ok, date_ok, _ = inspect_output(source, prediction["output"])
            schema += 1
            grounded += quotes_ok and date_ok
            canonical += canon_ok
            actual_points, actual_premises = signatures(result, source)
            empty_correct += negative and not result.model_dump(exclude_defaults=True, exclude_none=True)
        except (TypeError, ValidationError):
            pass
        tally(points, actual_points, expected_points)
        tally(premises, actual_premises, expected_premises)
        tally(mechanisms[expected["mechanism"]], actual_points, expected_points)
    return {"examples": len(gold), "schema_valid_rows": schema, "fully_grounded_rows": grounded,
            "canonical_valid_rows": canonical, "true_abstentions": empty_correct, "negative_rows": negatives,
            "critical_evidence": rates(points), "canonical_premise": rates(premises),
            "evidence_by_mechanism": {key: rates(count) for key, count in mechanisms.items()},
            "median_latency_ms": median([row["latency_ms"] for row in predictions if "latency_ms" in row])
            if any("latency_ms" in row for row in predictions) else None,
            "cases_with_examples": sum(bool(row.get("example_ids")) for row in predictions)}


def predict_local(model, path, *, runtime=False, enhanced=False):
    if path.exists():
        raise ValueError("Prediction output already exists. Use a new path.")
    runner = OpenAICompatibleProvider(base_url="http://127.0.0.1:11434/v1", kind="ollama",
                                      api_key_env="", model=model, timeout=60, retries=0)
    schema = json_line(Extraction.model_json_schema())
    examples, version = load_examples() if enhanced else ((), "")
    if enhanced and not examples:
        raise ValueError("No approved Adaption example artifact is available")
    with path.open("x", encoding="utf-8") as destination:
        for row in read_rows(HOLDOUT):
            example_ids = []
            started = perf_counter()
            try:
                if runtime:
                    instructions, data, example_ids = extraction_input(row["input"], examples)
                    output = runner.complete(**structured_prompt(Extraction, instructions, data))
                else:
                    output = runner.complete(system=row["instruction"] + "\nJSON Schema: " + schema,
                                             user=json_line({"document": row["input"]}))
                error = None
            except PROVIDER_ERRORS as exc:
                output, error = None, type(exc).__name__
            destination.write(json_line({"example_id": row["example_id"], "output": output, "error": error,
                                         "model": model, "example_ids": example_ids, "example_version": version,
                                         "prompt": "runtime" if runtime else "historical-holdout",
                                         "latency_ms": round((perf_counter() - started) * 1000)}) + "\n")
            destination.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate_cmd = commands.add_parser("validate-export")
    validate_cmd.add_argument("path", type=Path)
    validate_cmd.add_argument("--source-column", default="input")
    validate_cmd.add_argument("--output-column", default="output")
    predict = commands.add_parser("predict-local")
    predict.add_argument("--model", required=True)
    predict.add_argument("--output", required=True, type=Path)
    predict.add_argument("--runtime", action="store_true", help="Use ECHO's actual ingestion extraction prompt.")
    predict.add_argument("--enhanced", action="store_true", help="Use the runtime prompt with approved Adaption examples.")
    evaluate = commands.add_parser("compare")
    evaluate.add_argument("--baseline", required=True, type=Path)
    evaluate.add_argument("--adapted", type=Path)
    args = parser.parse_args()
    if args.command == "validate-export":
        result = validate_export(args.path, args.source_column, args.output_column)
    elif args.command == "predict-local":
        predict_local(args.model, args.output, runtime=args.runtime or args.enhanced, enhanced=args.enhanced)
        result = {"output": str(args.output), "holdout_sha256": sha(HOLDOUT)}
    else:
        gold = read_rows(HOLDOUT)
        result = {"holdout_sha256": sha(HOLDOUT), "baseline": score(read_rows(args.baseline), gold)}
        if args.adapted:
            if sha(args.adapted) == sha(args.baseline):
                raise ValueError("Baseline and adapted prediction files are identical")
            result["adapted"] = score(read_rows(args.adapted), gold)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
