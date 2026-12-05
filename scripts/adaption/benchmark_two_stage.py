"""Run and report the ECHO two-stage comparison using only the frozen development split."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import quantiles

from pydantic import ValidationError

from app.generation import Extraction
from dataset import json_line, read_rows, sha
from echo1k_diagnose import TracedOllama, sample
from echo1k_eval import BUNDLE, RUNTIME, frozen_gold, summarize
from echo1k_two_stage import CLASSIFICATION, DISCOVERY, predict_pair
from evaluate import rates, signatures, tally


def extra_categories(output, source):
    points, _ = signatures(output, source)
    categories = {(field if role is None or field == "premises" else f"{field}:{role}", quote)
                  for field, role, _, quote in points}
    categories.update(("assumptions", item.evidence_span) for item in output.assumptions)
    if output.outcome:
        categories.add(("outcome", output.outcome.evidence_span))
    if output.event_date and output.date_evidence:
        categories.add(("event_date", output.date_evidence))
    return categories


def label_sets(categories):
    by_quote = defaultdict(set)
    for category, quote in categories:
        by_quote[quote].add(category)
    return by_quote


def classification_metrics(predictions, gold):
    by_id = {row["example_id"]: row for row in gold}
    counts = defaultdict(Counter)
    uncovered, missed_label, over_label = 0, 0, 0
    correct, compared, correct_discovered, compared_discovered, found = 0, 0, 0, 0, 0
    target_spans, target_discovered, overlapping_correct, overlapping_wrong = 0, 0, 0, 0
    for row in predictions:
        target = by_id[row["example_id"]]
        source = target["input"]
        expected = label_sets(extra_categories(Extraction.model_validate_json(target["output"]), source))
        try:
            actual = label_sets(extra_categories(Extraction.model_validate_json(row["output"]), source))
        except ValidationError:
            actual = {}
        for quote in expected.keys() | actual.keys():
            expected_labels = expected.get(quote, set())
            actual_labels = actual.get(quote, set())
            correct += expected_labels == actual_labels
            compared += 1
            uncovered += bool(expected_labels and not actual_labels)
            over_label += bool(actual_labels and not expected_labels)
            overlapping_correct += bool(expected_labels and actual_labels == expected_labels)
            overlapping_wrong += bool(expected_labels and actual_labels and expected_labels != actual_labels)
            for category in expected_labels | actual_labels:
                tally(counts[category], actual_labels & {category}, expected_labels & {category})
        if "discovered_ids" in row:
            excerpts = row["excerpts"]
            discovered = {excerpts[str(index)] for index in row["discovered_ids"]}
            found += len(discovered)
            target_spans += len(expected)
            target_discovered += len(expected.keys() & discovered)
            for quote in discovered:
                compared_discovered += 1
                correct_discovered += expected.get(quote, set()) == actual.get(quote, set())
            missed_label += len((expected.keys() & discovered) - actual.keys())
    return {
        "label_set_accuracy_on_emitted_or_gold_spans": {"correct": correct, "total": compared},
        "label_set_accuracy_on_shared_spans": {
            "correct": overlapping_correct, "total": overlapping_correct + overlapping_wrong,
        },
        "label_set_accuracy_on_discovered_spans": {"correct": correct_discovered, "total": compared_discovered},
        "discovery": {"candidates": found, "matched_gold_spans": target_discovered, "gold_spans": target_spans},
        "gold_spans_without_output": uncovered, "overclassified_spans": over_label,
        "wrong_label_sets_on_shared_spans": overlapping_wrong,
        "discovered_gold_spans_without_output": missed_label,
        "per_category": {category: rates(counts[category]) for category in sorted(counts)},
    }


def aggregate(predictions, gold):
    metrics = summarize(predictions, gold)
    latency = [row["latency_ms"] for row in predictions]
    return {
        **metrics, **classification_metrics(predictions, gold),
        "p95_latency_ms": quantiles(latency, n=20, method="inclusive")[-1] if len(latency) > 1 else latency[0],
        "verification_rejections": dict(Counter(
            item["reason"] for row in predictions for item in row.get("rejected", ())
        )),
    }


def run(args):
    gold, fingerprint = frozen_gold(args.bundle, "dev")
    if args.smoke:
        gold = sample(gold)
    args.output.mkdir(exist_ok=False)
    output = args.output / "predictions.jsonl"
    runner = TracedOllama(base_url="http://127.0.0.1:11434/v1", kind="ollama",
                          api_key_env="", model=RUNTIME, timeout=90, retries=0)
    with output.open("x", encoding="utf-8") as destination:
        for index, row in enumerate(gold, 1):
            for prediction in predict_pair(runner, row):
                destination.write(json_line(prediction) + "\n")
            destination.flush()
            print(f"{index}/{len(gold)} development cases", flush=True)
    report(output, gold, fingerprint, args.output / "report.json")


def report(staged, gold, fingerprint, destination, *, baselines=None):
    predictions = read_rows(staged)
    hashes = {"two_stage": sha(staged)}
    prompt_hashes = {name: sha256(prompt.encode()).hexdigest()
                     for name, prompt in (("discovery", DISCOVERY), ("classification", CLASSIFICATION))}
    if baselines:
        baseline_manifest = json.loads(baselines.with_name("report.json").read_text(encoding="utf-8"))
        staged_manifest = json.loads(staged.with_name("report.json").read_text(encoding="utf-8"))
        if (baseline_manifest["split_sha256"] != fingerprint
                or baseline_manifest["predictions_sha256"] != sha(baselines) or baseline_manifest["model"] != RUNTIME):
            raise ValueError("Baseline report does not match the dataset, model, or prediction bytes")
        if (staged_manifest["split_sha256"] != fingerprint or staged_manifest["model"] != RUNTIME
                or staged_manifest["prediction_hashes"]["two_stage"] != hashes["two_stage"]
                or staged_manifest["prompt_sha256"] != prompt_hashes):
            raise ValueError("Staged report does not match the dataset, model, prompts, or prediction bytes")
        predictions.extend({**row, "arm": "B" if row["arm"] == "E" else row["arm"]}
                           for row in read_rows(baselines) if row["arm"] in ("A", "E"))
        hashes["baselines"] = sha(baselines)
    arms = ("A", "B", "C", "D") if baselines else ("C", "D")
    result = {
        "split": "dev", "split_sha256": fingerprint, "cases": len(gold), "model": RUNTIME,
        "prediction_hashes": hashes,
        "prompt_sha256": prompt_hashes,
        "arms": {arm: aggregate([row for row in predictions if row["arm"] == arm], gold) for arm in arms},
    }
    with destination.open("x", encoding="utf-8") as stream:
        stream.write(json.dumps(result, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    actions = parser.add_subparsers(dest="command", required=True)
    evaluate = actions.add_parser("run")
    evaluate.add_argument("--output", type=Path, required=True)
    evaluate.add_argument("--smoke", action="store_true")
    compare = actions.add_parser("compare")
    compare.add_argument("--baselines", type=Path, required=True)
    compare.add_argument("--two-stage", type=Path, required=True)
    compare.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        run(args)
    else:
        gold, fingerprint = frozen_gold(args.bundle, "dev")
        report(args.two_stage, gold, fingerprint, args.output, baselines=args.baselines)


if __name__ == "__main__":
    main()
