"""Paired local A/B/C/D extraction test. This command never calls Adaption."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from corpus import HOLDOUT, TRAIN
from dataset import OUTPUT, build_rows, json_line, sha, validate
from evaluate import score
from independent_cases import INDEPENDENT
from app.adaption_examples import EXAMPLES, Example, load_examples
from app.generation import Extraction, PROVIDER_ERRORS, extraction_input, structured_prompt
from app.providers import OpenAICompatibleProvider
from app.selective import verified_output

ARMS = ("A", "B", "C", "D")
NAMES = {"A": "Original, no examples", "B": "Reviewed original examples",
         "C": "Adaption export examples", "D": "Selective extraction with fallback"}


def independent():
    gold = list(build_rows(INDEPENDENT, "independent"))
    validate(gold)
    canonical = lambda text: " ".join(text.casefold().split())
    inputs = {canonical(row[2]) for row in TRAIN + HOLDOUT}
    fresh = {canonical(row["input"]) for row in gold}
    if fresh & inputs or len(fresh) != len(gold):
        raise ValueError("Fresh benchmark overlaps training or development data")
    return gold


def libraries(pack=EXAMPLES):
    original = tuple(Example(row["example_id"], row["input"], json.loads(row["output"]), row["mechanism"])
                     for row in build_rows(TRAIN, "train"))
    export, _ = load_examples(pack)
    if not export:
        raise ValueError("Missing reviewed Adaption pack")
    return {"A": (), "B": original, "C": export, "D": export}


def run(model, out, report, pack):
    gold, library = independent(), libraries(pack)
    fingerprint = sha256("\n".join(json_line(row) for row in gold).encode()).hexdigest()
    runner = OpenAICompatibleProvider(base_url="http://127.0.0.1:11434/v1", kind="ollama", api_key_env="",
                                      model=model, timeout=60, retries=0)
    predictions = {arm: [] for arm in ARMS}
    # Rotate the per-case order to distribute warm-up and time effects.
    with out.open("x", encoding="utf-8") as stream:
        for index, row in enumerate(gold):
            for arm in ARMS[index % 4:] + ARMS[:index % 4]:
                started = perf_counter()
                instructions, data, examples = extraction_input(row["input"], library[arm], selective=arm == "D")
                raw = None
                error = None
                try:
                    raw = runner.complete(**structured_prompt(Extraction, instructions, data))
                    parsed = Extraction.model_validate_json(raw)
                    raw_valid = True
                except PROVIDER_ERRORS as exc:
                    error, raw_valid = type(exc).__name__, False
                fallback = arm == "D" and (not raw_valid or not verified_output(parsed, row["input"]))
                result = {"example_id": row["example_id"], "output": "{}" if fallback else raw,
                          "raw_schema_valid": raw_valid, "arm": arm, "error": error, "fallback": fallback,
                          "example_ids": examples, "latency_ms": round((perf_counter() - started) * 1000)}
                predictions[arm].append(result)
                stream.write(json_line(result) + "\n")
                stream.flush()
    result = {"test_sha256": fingerprint, "cases": len(gold), "model": model,
              "decoding": "Ollama JSON mode, temperature 0, maximum 2400 output tokens",
              "predictions_sha256": sha(out), "pack_sha256": sha(pack), "arms": {}}
    for arm, rows in predictions.items():
        result["arms"][arm] = {"name": NAMES[arm], **score(rows, gold),
                               "raw_schema_valid_rows": sum(row["raw_schema_valid"] for row in rows),
                               "fallback_rows": sum(row["fallback"] for row in rows)}
    with report.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen3:4b-instruct-2507-q4_K_M")
    parser.add_argument("--out", type=Path, default=OUTPUT / "independent-predictions.jsonl")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--pack", type=Path, default=EXAMPLES)
    args = parser.parse_args()
    run(args.model, args.out, args.report, args.pack)
