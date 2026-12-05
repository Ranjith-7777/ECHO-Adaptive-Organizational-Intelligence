"""Admit only source-matched, reviewed Adaptive Data rows to the example pack."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from pydantic import ValidationError

from dataset import OUTPUT, inspect_output, read_rows, sha, validate
from evaluate import export_rows
from app.generation import EXTRACTION_SCHEMA, Extraction, canonical_premise
from app.registry import PREMISE_REGISTRY


def evidence_aligned(actual, expected):
    """Use the adjudicated source span and reject rewritten assertions."""
    return (expected["evidence_span"] in actual["evidence_span"]
            and actual["text"].strip() in {expected["text"].strip(), actual["evidence_span"].strip()})


def aligned(actual, expected):
    if isinstance(actual, list) and isinstance(expected, list):
        # Compare each fact once, including nested action reasons and decision blockers.
        remaining = expected[:]
        for item in actual:
            index = next((index for index, other in enumerate(remaining) if aligned(item, other)), None)
            if index is None:
                return False
            remaining.pop(index)
        return not remaining
    if not isinstance(actual, dict) or not isinstance(expected, dict):
        return actual == expected
    if actual.keys() != expected.keys():
        return False
    if "text" in actual and not evidence_aligned(actual, expected):
        return False
    if "key" in actual:
        return canonical_premise(Extraction.model_validate({"premises": [actual]}).premises[0]) == (
            canonical_premise(Extraction.model_validate({"premises": [expected]}).premises[0])
        ) and expected["evidence_span"] in actual["evidence_span"] and actual.get("resource") == expected.get("resource")
    return all(aligned(actual[key], expected[key]) for key in actual.keys() - {"text", "evidence_span"})


def wire_format(output):
    """Normalize observed serialization variants without inserting source facts."""
    changes = set()
    if isinstance(output, str):
        wrapper = re.fullmatch(r"\s*(?:\x60{3}json)\s*(.*?)\s*\x60{3}\s*", output, re.S | re.I)
        if wrapper:
            output = wrapper[1]
            changes.add("removed_json_wrapper")
        output = json.loads(output)
    if not isinstance(output, dict):
        raise ValueError("Expected a JSON object")
    if output and output.keys() <= PREMISE_REGISTRY.keys():
        premises = []
        for key, value in output.items():
            if value == "unknown":
                continue
            if not isinstance(value, dict) or "key" in value:
                raise ValueError("Unexpected shorthand premise")
            value = value.copy()
            if value.get("date_evidence") == "unknown":
                del value["date_evidence"]
            scalar = value.get("value")
            if isinstance(scalar, str):
                number = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(.*)", scalar)
                if not number:
                    raise ValueError("Expected a numeric premise")
                if number[2] and value.get("unit", number[2]) != number[2]:
                    raise ValueError("Conflicting explicit units")
                value["value"] = float(number[1]) if "." in number[1] else int(number[1])
                if number[2]:
                    value["unit"] = number[2]
            premises.append({"key": key, **value})
        output = {"premises": premises}
        changes.add("normalized_keyed_premises")
    return output, changes


def review(row, original, completion_column):
    output = row.get(completion_column)
    if not isinstance(output, (str, dict)):
        return None, "missing_adapted_completion", set()
    try:
        raw, changes = wire_format(output)
        result, quotes_ok, canonical_ok, date_ok, _ = inspect_output(
            original["input"], json.dumps(raw, ensure_ascii=False),
        )
    except (ValueError, TypeError, ValidationError):
        return None, "invalid_extraction_json", set()
    if not quotes_ok:
        return None, "nonverbatim_evidence", changes
    if not canonical_ok:
        return None, "invalid_premise_key_unit_or_value", changes
    if not date_ok:
        return None, "invalid_temporal_evidence", changes
    actual = result.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    expected = Extraction.model_validate_json(original["output"]).model_dump(
        mode="json", exclude_none=True, exclude_defaults=True,
    )
    if not aligned(actual, expected):
        return None, "disagrees_with_reviewed_targets", changes
    return actual, None, changes


def build_pack(path, dataset_id, run_id, source_column, completion_column, training_path=None):
    if completion_column in {"output", "original_completion"}:
        raise ValueError("Specify the Adaption-generated completion column, not the original target")
    training_path = training_path or OUTPUT / "train.jsonl"
    training = read_rows(training_path)
    validate(training)
    from benchmark_adaptive import independent
    from corpus import HOLDOUT
    from app.evidence import normalize

    reserved = {normalize(row["input"]).casefold() for row in independent()}
    reserved.update(normalize(row[2]).casefold() for row in HOLDOUT)
    for row in training:
        source = normalize(row["input"]).casefold()
        if not source or any(source in item or item in source for item in reserved):
            raise ValueError("Training contains held-out or development source text")
    by_source = {row["input"]: row for row in training}
    accepted = []
    rejected = []
    seen = set()
    changed_targets = 0
    transforms = Counter()
    for index, row in enumerate(export_rows(path), 1):
        source = row.get(source_column)
        original = by_source.get(source) if isinstance(source, str) else None
        if original is None or source in seen:
            rejected.append({"export_row": index, "reason": "unknown_or_duplicate_source"})
            continue
        seen.add(source)
        output, reason, formats = review(row, original, completion_column)
        if reason:
            rejected.append({"export_row": index, "example_id": original["example_id"], "reason": reason})
            continue
        transforms.update(formats)
        prior = Extraction.model_validate_json(original["output"]).model_dump(
            mode="json", exclude_none=True, exclude_defaults=True,
        )
        changed_targets += output != prior
        accepted.append({"row_id": original["example_id"], "source": source, "target": output,
                         "mechanism": original["mechanism"]})
    return {
        "schema_version": EXTRACTION_SCHEMA, "dataset_id": dataset_id, "run_id": run_id,
        "source_training_sha256": sha(training_path),
        "reviewed_at": datetime.now(timezone.utc).isoformat(), "export_sha256": sha(path),
        "validation": {"original_rows": len(training), "adapted_rows": len(accepted) + len(rejected),
                       "accepted_rows": len(accepted), "rejected_rows": len(rejected),
                       "changed_accepted_targets": changed_targets, "normalized_formats": dict(transforms),
                       "accepted_by_mechanism": dict(Counter(item["mechanism"] for item in accepted)),
                       "rejection_reasons": dict(Counter(item["reason"] for item in rejected))},
        "rejected": rejected, "examples": sorted(accepted, key=lambda item: item["row_id"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path)
    parser.add_argument("--dataset-id", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--source-column", default="input")
    parser.add_argument("--completion-column", default="enhanced_completion")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--training", type=Path, help="Use the versioned JSONL when reviewing a new lifecycle export.")
    parser.add_argument("--training-sha256")
    args = parser.parse_args()
    if args.training and sha(args.training) != args.training_sha256:
        parser.error("A custom training file must match the approved --training-sha256")
    pack = build_pack(args.export, args.dataset_id, args.run_id, args.source_column, args.completion_column, args.training)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(pack, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    print(json.dumps(pack["validation"], indent=2))
    if not pack["examples"]:
        raise SystemExit("No exported rows were accepted for runtime use.")


if __name__ == "__main__":
    main()
