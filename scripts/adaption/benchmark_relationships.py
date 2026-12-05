"""Audit and evaluate relationship extraction without opening the held-out split by default."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

import httpx

from app.adaption_examples import EXAMPLES, Example, select_examples
from app.generation import Extraction
from benchmark_adaptive import libraries
from benchmark_two_stage import aggregate
from dataset import json_line, read_rows, sha
from echo1k_diagnose import TracedOllama, sample
from echo1k_eval import BUNDLE, FROZEN, RUNTIME, frozen_gold
from echo1k_relationships import CLASSIFY, DISCOVERY, discover, predict, prepare
from evaluate import signatures

ROOT = Path(__file__).resolve().parents[2]
ARMS = ("none", "original", "export")
ENDPOINT = "http://127.0.0.1:11434"
FILES = (
    "scripts/adaption/benchmark_relationships.py", "scripts/adaption/echo1k_relationships.py",
    "scripts/adaption/echo1k_two_stage.py", "scripts/adaption/echo1k_diagnose.py",
    "scripts/adaption/echo1k_eval.py", "scripts/adaption/benchmark_two_stage.py",
    "scripts/adaption/benchmark_adaptive.py", "scripts/adaption/corpus.py",
    "scripts/adaption/dataset.py", "scripts/adaption/evaluate.py", "scripts/adaption/echo1k_manifest.json",
    "backend/app/registry.py", "backend/app/generation.py", "backend/app/providers.py",
    "backend/app/adaption_examples.py", "backend/app/selective.py", "backend/app/evidence.py",
)


def example_libraries():
    """Pair identical source records, holding membership, IDs and retrieval order fixed."""
    raw = libraries()
    original = {example.source: example for example in raw["B"]}
    paired = [(original[entry.source], entry) for entry in raw["C"]]
    if len(paired) != len({entry.source for entry in raw["C"]}):
        raise ValueError("Duplicate source in reviewed Adaption pack")
    return {
        "none": (),
        "original": tuple(Example(a.row_id, a.source, a.target, a.mechanism) for a, _ in paired),
        "export": tuple(Example(a.row_id, b.source, b.target, a.mechanism) for a, b in paired),
    }


def normalized_target(example):
    return Extraction.model_validate(example.target).model_dump(mode="json", exclude_none=True,
                                                                exclude_defaults=True)


def demonstrations(source, library):
    return [(item.row_id, {"source": item.source, "reviewed_extraction": normalized_target(item)})
            for item in select_examples(source, library, limit=2, selective=True)]


def model_digest():
    response = httpx.get(ENDPOINT + "/api/tags", timeout=10)
    response.raise_for_status()
    return next(item["digest"] for item in response.json()["models"] if item["name"] == RUNTIME)


def configuration(packs):
    prompt = {"discovery": DISCOVERY, "classification": CLASSIFY}
    return {
        "model": RUNTIME, "model_digest": model_digest(), "endpoint": ENDPOINT,
        "temperature": 0, "max_tokens": 2400, "example_limit": 2, "adaption_artifact_sha256": sha(EXAMPLES),
        "prompt_sha256": {name: sha256(text.encode()).hexdigest() for name, text in prompt.items()},
        "source_sha256": {name: sha(ROOT / name) for name in FILES},
        "example_pack_sha256": {name: sha256(json_line([
            {"id": item.row_id, "source": item.source, "target": normalized_target(item),
             "mechanism": item.mechanism} for item in sorted(pack, key=lambda item: item.row_id)
        ]).encode()).hexdigest() for name, pack in packs.items()},
        "matched_example_count": len(packs["original"]),
        "matched_examples_same_normalized_target": sum(
            normalized_target(a) == normalized_target(b)
            for a, b in zip(packs["original"], packs["export"], strict=True)
        ),
    }


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(data, indent=2) + "\n")


def relationship_metrics(predictions, gold):
    source_by_id = {item["example_id"]: item["input"] for item in gold}
    counts = Counter()
    verified = 0
    for row in predictions:
        source = source_by_id[row["example_id"]]
        for edge in row["relations"]:
            counts[edge["relation"]] += 1
            quote = edge["evidence_span"]
            verified += (quote in source and edge["subject"] in quote and edge["object"] in quote)
    return {"emitted": dict(counts), "literal_source_supported": verified, "total": sum(counts.values())}


def run(bundle, output, arms, *, smoke=False, release=None, baseline=None):
    packs = example_libraries()
    config = configuration(packs)
    split = "dev"
    if release is not None:
        frozen = json.loads(release.read_text(encoding="utf-8"))
        if frozen["configuration"] != config or frozen["arm"] not in ARMS:
            raise ValueError("Frozen candidate config, model or sources differ from this checkout")
        if not eligible(frozen["development_metrics"]):
            raise ValueError("Frozen candidate lacks qualifying development results")
        split, arms = "test", (frozen["arm"],)
    gold, fingerprint = frozen_gold(bundle, split)
    if smoke:
        gold = sample(gold)
    for arm in arms:
        texts = {item.source.strip().casefold() for item in packs[arm]}
        if any(row["input"].strip().casefold() in texts for row in gold):
            raise ValueError("An evaluation source overlaps the example pack")
    output.mkdir(exist_ok=False)
    output_file = output / "predictions.jsonl"
    runner = TracedOllama(base_url=ENDPOINT + "/v1", kind="ollama", api_key_env="",
                          model=RUNTIME, timeout=90, retries=0)
    with output_file.open("x", encoding="utf-8") as stream:
        for i, gold_row in enumerate(gold):
            row = {key: gold_row[key] for key in ("example_id", "input")}
            prepared = prepare(row["input"])
            discovery, trace = discover(runner, prepared)
            offset = i % len(arms)
            for arm in arms[offset:] + arms[:offset]:
                examples = demonstrations(row["input"], packs[arm])
                result = predict(runner, row, prepared, discovery, trace, examples, arm)
                result["example_payload_sha256"] = sha256(json_line(examples).encode()).hexdigest()
                stream.write(json_line(result) + "\n")
            stream.flush()
            print(f"{i + 1}/{len(gold)} {split} cases", flush=True)
    predictions = read_rows(output_file)
    metrics = {}
    for arm in arms:
        selected = [row for row in predictions if row["arm"] == arm]
        metrics[arm] = {**aggregate(selected, gold), "relationships": relationship_metrics(selected, gold)}
    example_hashes = {(r["arm"], r["example_id"]): r["example_payload_sha256"] for r in predictions}
    matched_prompts = (sum(example_hashes["original", row["example_id"]] == example_hashes["export", row["example_id"]]
                           for row in gold) if {"original", "export"} <= set(arms) else None)
    result = {
        "split": split, "split_sha256": fingerprint, "cases": len(gold), "configuration": config,
        "predictions_sha256": sha(output_file), "arms": metrics,
        "identical_example_payload_cases": matched_prompts,
    }
    if baseline:
        old = json.loads(baseline.read_text(encoding="utf-8"))
        if old["split"] != split or old["split_sha256"] != fingerprint or old["cases"] != len(gold):
            raise ValueError("Baseline uses a different evaluation cohort")
        result["baseline_two_stage_D"] = old["arms"]["D"]
    write_json(output / "report.json", result)


def audit(bundle, baseline, output):
    gold, fingerprint = frozen_gold(bundle, "dev")
    record = json.loads(baseline.with_name("report.json").read_text(encoding="utf-8"))
    if record["split_sha256"] != fingerprint or record["prediction_hashes"]["two_stage"] != sha(baseline):
        raise ValueError("Baseline predictions do not match the development report")
    by_id = {row["example_id"]: row for row in gold}
    findings = []
    predictions = [row for row in read_rows(baseline) if row["arm"] == "D"]
    aggregate(predictions, gold)  # Reject an incomplete or duplicate cohort.
    for prediction in predictions:
        target = by_id[prediction["example_id"]]
        source = target["input"]
        expected, _ = signatures(Extraction.model_validate_json(target["output"]), source)
        actual, _ = signatures(Extraction.model_validate_json(prediction["output"]), source)
        for field, role, offset, quote in sorted(actual - expected, key=lambda item: (item[2], item[0])):
            alternatives = sorted({f"{f}:{r}" if r else f for f, r, _, q in expected if q == quote})
            findings.append({
                "example_id": target["example_id"], "field": field, "role_or_key": role, "source_offset": offset,
                "evidence_span": quote, "gold_labels_on_same_span": alternatives,
                "classification": "wrong_or_extra_label" if alternatives else "non_target_span",
            })
    write_json(output, {
        "split": "dev", "split_sha256": fingerprint, "predictions_sha256": sha(baseline),
        "counts": dict(Counter(row["classification"] for row in findings)), "false_positives": findings,
    })


def eligible(metrics):
    evidence = metrics["critical_evidence"]
    dependencies = metrics["per_category"]["dependencies"]
    premises = metrics["canonical_premise"]
    return (
        evidence["precision"] is not None and evidence["precision"] >= .85
        and evidence["recall"] is not None and evidence["recall"] >= .80 and evidence["f1"] >= .82
        and dependencies["tp"] >= 9 and premises["tp"] == 9 and not premises["fp"]
        and metrics["true_abstentions_without_fallback"] == 15 and not metrics["provider_failures"]
    )


def freeze(report, arm, output):
    record = json.loads(report.read_text(encoding="utf-8"))
    dev = json.loads(FROZEN.read_text(encoding="utf-8"))["splits"]["dev"]
    if (record["split"] != "dev" or record["cases"] != dev["rows"] or record["split_sha256"] != dev["sha256"]
            or record["predictions_sha256"] != sha(report.with_name("predictions.jsonl"))):
        raise ValueError("Expected a complete frozen-development report and matching predictions")
    if record["configuration"] != configuration(example_libraries()):
        raise ValueError("Model or source configuration changed since evaluation")
    if not eligible(record["arms"][arm]):
        raise ValueError("Development results do not satisfy the candidate freeze gate")
    write_json(output, {
        "arm": arm, "configuration": record["configuration"], "development_report_sha256": sha(report),
        "development_split_sha256": dev["sha256"], "development_metrics": record["arms"][arm],
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    commands = parser.add_subparsers(dest="command", required=True)
    development = commands.add_parser("run")
    development.add_argument("--arms", nargs="+", choices=ARMS, default=ARMS)
    development.add_argument("--output", type=Path, required=True)
    development.add_argument("--baseline-report", type=Path)
    development.add_argument("--smoke", action="store_true")
    review = commands.add_parser("audit")
    review.add_argument("--baseline-predictions", type=Path, required=True)
    review.add_argument("--output", type=Path, required=True)
    finalize = commands.add_parser("freeze")
    finalize.add_argument("--report", type=Path, required=True)
    finalize.add_argument("--arm", choices=ARMS, required=True)
    finalize.add_argument("--output", type=Path, required=True)
    independent = commands.add_parser("independent")
    independent.add_argument("--candidate", type=Path, required=True)
    independent.add_argument("--output", type=Path, required=True)
    independent.add_argument("--approve-frozen-test", action="store_true", required=True)
    args = parser.parse_args()
    if args.command == "run":
        if len(set(args.arms)) != len(args.arms) or (args.smoke and args.baseline_report):
            parser.error("Choose distinct arms and use a full cohort for baseline comparison")
        run(args.bundle, args.output, args.arms, smoke=args.smoke, baseline=args.baseline_report)
    elif args.command == "audit":
        audit(args.bundle, args.baseline_predictions, args.output)
    elif args.command == "freeze":
        freeze(args.report, args.arm, args.output)
    else:
        run(args.bundle, args.output, (), release=args.candidate)


if __name__ == "__main__":
    main()
