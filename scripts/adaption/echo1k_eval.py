"""Run the frozen ECHO-1K extraction comparison against local providers."""

import argparse
from collections import defaultdict
from hashlib import file_digest
import json
from pathlib import Path
from time import perf_counter
from urllib.parse import urlsplit

from dataset import OUTPUT, json_line, read_rows, sha
from echo1k_corpus import walk_quotes
from evaluate import score, signatures
from app.adaption_examples import EXAMPLES, load_examples
from app.generation import (Extraction, PROVIDER_ERRORS, canonical_premise, extraction_input,
                            structured_prompt, supports_number)
from app.providers import OpenAICompatibleProvider
from app.selective import verified_output

BUNDLE = OUTPUT / "echo1k-v1"
FROZEN = Path(__file__).with_name("echo1k_manifest.json")
RUNTIME = "qwen3:4b-instruct-2507-q4_K_M"
ARMS = ("A", "B", "C", "D")


def checkpoint_sha(path):
    with path.open("rb") as archive:
        return file_digest(archive, "sha256").hexdigest()


def frozen_gold(bundle, split):
    if split not in ("train", "dev", "test"):
        raise ValueError("Unknown frozen split.")
    path = bundle / f"{split}.gold.jsonl"
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))["splits"][split]
    if sha(path) != frozen["sha256"]:
        raise ValueError(f"{split} artifact differs from the committed manifest.")
    rows = read_rows(path)
    if len(rows) != frozen["rows"]:
        raise ValueError(f"{split} row count differs from the committed manifest.")
    return rows, frozen["sha256"]


def unsupported(parsed, source):
    """Count citation, arithmetic and date violations in schema-valid claims."""
    payload = parsed.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
    payload.pop("date_evidence", None)
    quotes = list(walk_quotes(payload))
    violations = sum(not quote.strip() or quote not in source for quote in quotes)
    violations += sum(
        bool(item.evidence_span.strip()) and item.evidence_span in source
        and (canonical_premise(item) is None or not supports_number(item))
        for item in parsed.premises
    )
    if parsed.event_date or parsed.date_evidence:
        date = parsed.event_date.isoformat() if parsed.event_date else ""
        evidence = parsed.date_evidence or ""
        violations += not (date and evidence in source and date in evidence)
        return violations, len(quotes) + 1
    return violations, len(quotes)


def predict(runner, row, arm, examples):
    start = perf_counter()
    instructions, data, ids = extraction_input(row["input"], examples if arm == "B" else (),
                                               selective=arm == "B")
    raw, parsed, error = None, None, None
    try:
        raw = runner.complete(**structured_prompt(Extraction, instructions, data))
        parsed = Extraction.model_validate_json(raw)
    except PROVIDER_ERRORS as exc:
        error = type(exc).__name__
    fallback = arm == "B" and (parsed is None or not verified_output(parsed, row["input"]))
    bad, total = unsupported(parsed, row["input"]) if parsed else (0, 0)
    return {"example_id": row["example_id"], "arm": arm, "model": runner.model,
            "output": "{}" if fallback else raw, "raw_output": raw, "raw_schema_valid": parsed is not None,
            "provider_failed": raw is None, "error": error, "fallback": fallback,
            "example_ids": ids, "unsupported_claims": bad, "measurable_claims": total,
            "latency_ms": round((perf_counter() - start) * 1000)}


def local_provider(endpoint, model, *, ollama, timeout):
    parts = urlsplit(endpoint)
    if (parts.scheme not in ("http", "https") or parts.hostname not in ("127.0.0.1", "::1", "localhost")
            or parts.username or parts.password or parts.query or parts.fragment):
        raise ValueError("Evaluation endpoints must be credential-free loopback URLs.")
    return OpenAICompatibleProvider(
        base_url=endpoint, kind="ollama" if ollama else "openai_compatible",
        api_key_env="ECHO_EVAL_LOCAL_API_KEY", model=model, timeout=timeout, retries=0,
    )


def summarize(rows, gold):
    bad = sum(row["unsupported_claims"] for row in rows)
    total = sum(row["measurable_claims"] for row in rows)
    abstentions = model_abstentions = negative_model_abstentions = grounded_nonempty = correct_positive = 0
    covered_positive = matched_positive = emitted_bad = emitted_total = 0
    labels = {row["example_id"]: row for row in gold}
    metrics = score(rows, gold)
    positives = len(gold) - metrics["negative_rows"]
    for row in rows:
        label = labels[row["example_id"]]
        try:
            parsed = Extraction.model_validate_json(row["output"])
        except (ValueError, TypeError):
            continue
        empty = not parsed.model_dump(exclude_none=True, exclude_defaults=True)
        positive = json.loads(label["output"]) != {}
        abstentions += empty
        model_abstentions += empty and not row["fallback"]
        negative_model_abstentions += not positive and empty and not row["fallback"]
        points, _ = signatures(parsed, label["input"])
        expected, _ = signatures(Extraction.model_validate_json(label["output"]), label["input"])
        supported_points = any(offset >= 0 and quote.strip() for _, _, offset, quote in points)
        covered_positive += positive and supported_points
        matched_positive += positive and bool(points & expected)
        violations, claims = unsupported(parsed, label["input"])
        emitted_bad += violations
        emitted_total += claims
        grounded_nonempty += claims > 0 and not violations
        correct_positive += positive and not empty and not row["fallback"]
    return {
        **metrics, "raw_schema_valid_rows": sum(row["raw_schema_valid"] for row in rows),
        "provider_failures": sum(row["provider_failed"] for row in rows),
        "fallback_rows": sum(row["fallback"] for row in rows),
        "unsupported_claims": bad, "measurable_claims": total,
        "unsupported_claim_rate": bad / total if total else None,
        "emitted_unsupported_claims": emitted_bad, "emitted_measurable_claims": emitted_total,
        "emitted_unsupported_claim_rate": emitted_bad / emitted_total if emitted_total else None,
        "abstentions": abstentions,
        "abstentions_without_fallback": model_abstentions,
        "true_abstentions_without_fallback": negative_model_abstentions,
        "abstention_precision": metrics["true_abstentions"] / abstentions if abstentions else None,
        "abstention_recall": metrics["true_abstentions"] / metrics["negative_rows"]
        if metrics["negative_rows"] else None,
        "positive_critical_claim_coverage": covered_positive / positives if positives else None,
        "positive_exact_match_coverage": matched_positive / positives if positives else None,
        "grounded_nonempty_rows": grounded_nonempty,
        "abstention_decision_accuracy": (metrics["true_abstentions"] + correct_positive) / len(gold)
        if gold else None,
    }


def run(args):
    gold, fingerprint = frozen_gold(args.bundle, args.split)
    if args.limit is not None:
        if args.split != "dev" or not 0 < args.limit < len(gold):
            raise ValueError("--limit is only for a smaller development smoke run.")
        by_mechanism = defaultdict(list)
        for row in gold:
            by_mechanism[row["mechanism"]].append(row)
        groups = tuple(by_mechanism.values())
        gold = [group[index] for index in range(max(map(len, groups))) for group in groups
                if index < len(group)][:args.limit]
    if args.out == args.report or args.out.exists() or args.report.exists():
        raise ValueError("Use two new output paths.")
    if bool(args.trained_model) != bool(args.trained_artifact):
        raise ValueError("Provide the trained model ID and checkpoint archive together.")
    if args.trained_model and (not args.base_model or args.base_model == args.trained_model
                               or not args.trained_artifact or not args.trained_artifact.is_file()):
        raise ValueError("D requires a distinct model ID, a checkpoint archive, and paired base arm C.")
    runtime = local_provider(args.runtime_url, args.runtime_model, ollama=True, timeout=args.timeout)
    runners = {"A": runtime, "B": runtime}
    for arm, model in (("C", args.base_model), ("D", args.trained_model)):
        if model:
            runners[arm] = local_provider(args.candidate_url, model, ollama=False, timeout=args.timeout)
            if not runners[arm].credential_present:
                raise ValueError("Set ECHO_EVAL_LOCAL_API_KEY for the candidate loopback serving runtime.")
    examples, version = load_examples(EXAMPLES)
    if not examples:
        raise ValueError("Missing reviewed selective extraction example pack.")
    predictions = {arm: [] for arm in runners}
    order = tuple(runners)
    with args.out.open("x", encoding="utf-8") as destination:
        for index, row in enumerate(gold):
            offset = index % len(order)
            for arm in order[offset:] + order[:offset]:
                prediction = predict(runners[arm], row, arm, examples)
                predictions[arm].append(prediction)
                destination.write(json_line(prediction) + "\n")
            destination.flush()
    result = {"split": args.split, "split_sha256": fingerprint, "cases": len(gold),
              "complete_split": args.limit is None, "pack_sha256": sha(EXAMPLES), "pack_version": version,
              "checkpoint_sha256": checkpoint_sha(args.trained_artifact) if args.trained_artifact else None,
              "predictions_sha256": sha(args.out), "runtime_url": args.runtime_url,
              "candidate_url": args.candidate_url if args.base_model else None,
              "decoding": {"temperature": 0, "max_tokens": 2400, "ollama_json_mode": ["A", "B"]},
              "arms": {}}
    groups = defaultdict(list)
    for example in gold:
        groups[example["mechanism"]].append(example)
    for arm, rows in predictions.items():
        by_id = {row["example_id"]: row for row in rows}
        result["arms"][arm] = {
            **summarize(rows, gold), "model": runners[arm].model,
            "by_mechanism": {
                mechanism: summarize([by_id[row["example_id"]] for row in group], group)
                for mechanism, group in groups.items()
            },
        }
    with args.report.open("x", encoding="utf-8") as destination:
        destination.write(json.dumps(result, indent=2) + "\n")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    parser.add_argument("--split", choices=("dev", "test"), default="dev")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--runtime-url", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--runtime-model", default=RUNTIME)
    parser.add_argument("--candidate-url", default="http://127.0.0.1:8001/v1")
    parser.add_argument("--base-model")
    parser.add_argument("--trained-model")
    parser.add_argument("--trained-artifact", type=Path)
    parser.add_argument("--timeout", type=float, default=90)
    print(json.dumps(run(parser.parse_args()), indent=2))
