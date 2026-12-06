"""Compare the public Qwen base with and without the exported adapter on frozen ECHO-1K."""

import argparse
from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
from statistics import mean, median
from time import perf_counter
from types import SimpleNamespace
from unittest.mock import patch

from dataset import json_line, sha
from echo1k_eval import BUNDLE, checkpoint_sha, frozen_gold, summarize, unsupported
from app.generation import Extraction, extraction_input, structured_prompt
from app import replay
from app.config import Settings
from app.selective import verified_output
from pydantic import ValidationError

BASE = "Qwen/Qwen3.5-2B"
REVISION = "15852e8c16360a2fea060d615a32b45270f8a8fc"
BASE_WEIGHTS_SHA256 = "aa33250c4fc64891ddfaba3a314fd9542ea371843c387178b425fbcc5ed680b1"
ADAPTER_SHA256 = "84a8f780ed2b315c8e6324afeb5709280528f74e78a1e6b0cf11d6caf175ea79"
MAX_NEW_TOKENS = 2400


def message(source):
    instructions, data, _ = extraction_input(source)
    prompt = structured_prompt(Extraction, instructions, data)
    return [{"role": "user", "content": prompt["system"] + "\n\nInput:\n" + prompt["user"]}]


def prediction(row, raw, latency):
    try:
        json.loads(raw)
        json_valid = True
    except ValueError:
        json_valid = False
    try:
        parsed = Extraction.model_validate_json(raw)
    except ValidationError:
        parsed = None
    bad, measured = unsupported(parsed, row["input"]) if parsed is not None else (0, 0)
    return dict(example_id=row["example_id"], output=raw, json_valid=json_valid,
                raw_schema_valid=parsed is not None, unsupported_claims=bad, measurable_claims=measured,
                provider_failed=False, fallback=False, latency_ms=round(latency, 2))


def replay_with_outputs(outputs):
    """Run the existing replay with guarded extractions in an isolated memory store."""
    ingest = replay.ingest
    accepted = set()
    for source, raw in outputs.items():
        try:
            if verified_output(Extraction.model_validate_json(raw), source):
                accepted.add(source)
        except ValidationError:
            continue

    def synthetic_ingest(store, request, providers, actor):
        source = request.content
        if source in accepted:
            llm = SimpleNamespace(model="offline-replay", complete=lambda **_: outputs[source])
            return ingest(store, request.model_copy(update={"share_with_provider": True}),
                          replace(providers, llm=llm, llm_name="offline-replay"), actor)
        return ingest(store, request, providers, actor)

    settings = Settings(_env_file=None, adaption_examples_enabled=False,
                        selective_extraction_enabled=False, adaption_promotion_file=None)
    with patch.object(replay, "ingest", synthetic_ingest), patch(
        "app.services.get_settings", return_value=settings,
    ):
        result = replay.run_replay().model_dump(mode="json")
    return {**result, "grounding_gate_accepted": len(accepted), "synthetic_sources": len(outputs)}


def run(args):
    import torch
    from huggingface_hub import hf_hub_download
    from peft import PeftModel, get_peft_model_state_dict
    from safetensors.torch import load_file
    from transformers import AutoModelForImageTextToText, AutoTokenizer

    if not torch.cuda.is_available():
        raise RuntimeError("The local paired benchmark requires CUDA.")
    if (args.predictions.resolve() == args.report.resolve()
            or args.predictions.exists() or args.report.exists()):
        raise ValueError("Use two distinct new output paths.")
    gold, fingerprint = frozen_gold(BUNDLE, args.split)
    archive = BUNDLE / "3845861a-best.tgz"
    adapter = BUNDLE / "3845861a-adapter"
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    if (sha(archive) != ADAPTER_SHA256
            or sha(adapter / "adapter_model.safetensors") != evidence["checkpoint"]["adapter_sha256"]):
        raise ValueError("Checkpoint digest mismatch")
    weights = Path(hf_hub_download(BASE, "model.safetensors-00001-of-00001.safetensors",
                                   revision=REVISION, local_files_only=True))
    if checkpoint_sha(weights) != BASE_WEIGHTS_SHA256:
        raise ValueError("Public base weight digest mismatch")
    tokenizer = AutoTokenizer.from_pretrained(BASE, revision=REVISION, local_files_only=True,
                                               padding_side="left")
    base = AutoModelForImageTextToText.from_pretrained(
        BASE, revision=REVISION, local_files_only=True, dtype=torch.bfloat16, device_map={"": "cuda"},
        use_kernels=False,
    )
    model = PeftModel.from_pretrained(base, adapter).eval()
    exported = load_file(adapter / "adapter_model.safetensors")
    loaded = get_peft_model_state_dict(model)
    if exported.keys() != loaded.keys() or any(
        not torch.equal(tensor, loaded[key].detach().cpu().to(tensor.dtype))
        for key, tensor in exported.items()
    ):
        raise RuntimeError("Loaded adapter parameters differ from the checkpoint")

    def generate(rows, max_new_tokens=MAX_NEW_TOKENS):
        prompts = [tokenizer.apply_chat_template(message(row["input"]), tokenize=False,
                                                add_generation_prompt=True, enable_thinking=False)
                   for row in rows]
        tokens = tokenizer(prompts, padding=True, add_special_tokens=False, return_tensors="pt").to("cuda")
        torch.cuda.synchronize()
        started = perf_counter()
        with torch.inference_mode():
            output = model.generate(**tokens, do_sample=False, max_new_tokens=max_new_tokens)
        torch.cuda.synchronize()
        elapsed = (perf_counter() - started) * 1000
        completions = tokenizer.batch_decode(output[:, tokens.input_ids.shape[1]:], skip_special_tokens=True)
        return completions, elapsed

    warmup, _ = frozen_gold(BUNDLE, "dev")
    for context in (model.disable_adapter(), nullcontext()):
        with context:
            generate(warmup[:1], max_new_tokens=16)
    results = {"base": [], "adapted": []}
    batch_times = {arm: [] for arm in results}
    with args.predictions.open("x", encoding="utf-8") as stream:
        for offset in range(0, len(gold), args.batch_size):
            rows = gold[offset:offset + args.batch_size]
            order = list(results)[::1 if (offset // args.batch_size) % 2 == 0 else -1]
            for arm in order:
                with model.disable_adapter() if arm == "base" else nullcontext():
                    outputs, elapsed = generate(rows)
                batch_times[arm].append(elapsed)
                for row, raw in zip(rows, outputs, strict=True):
                    record = prediction(row, raw, elapsed)
                    results[arm].append(record)
                    stream.write(json_line({**record, "arm": arm}) + "\n")
                stream.flush()
            print(f"{offset + len(rows)}/{len(gold)} paired rows", flush=True)
    report = {"split": args.split, "split_sha256": fingerprint, "cases": len(gold),
              "base_model": BASE, "public_base_revision": REVISION, "run_id": evidence["run_id"],
              "public_base_weights_sha256": BASE_WEIGHTS_SHA256,
              "checkpoint_sha256": ADAPTER_SHA256, "predictions_sha256": sha(args.predictions),
              "latency_unit": "per request batch milliseconds", "batch_size": args.batch_size,
              "decode": "greedy, thinking disabled, BF16, identical prompt serialization",
              "max_new_tokens": MAX_NEW_TOKENS, "gpu": torch.cuda.get_device_name(), "arms": {}}
    for arm, rows in results.items():
        metrics = summarize(rows, gold)
        silent = {row["example_id"] for row in gold if row["mechanism"] == "negative"}
        false_interventions = sum(
            row["example_id"] in silent and row["raw_schema_valid"]
            and bool(Extraction.model_validate_json(row["output"]).model_dump(
                exclude_defaults=True, exclude_none=True
            ))
            for row in rows
        )
        f1s = [values["f1"] for key, values in metrics["evidence_by_mechanism"].items()
               if key != "negative"]
        report["arms"][arm] = {**metrics, "json_valid_rows": sum(row["json_valid"] for row in rows),
                               "false_interventions": false_interventions,
                               "silent_cases": len(silent),
                               "macro_positive_mechanism_f1": mean(f1s),
                               "median_latency_ms": median(batch_times[arm])}
    if args.split == "test":
        replay_rows = [{"input": source.content} for _, source in [*replay.BASE, *replay.UPDATES]]
        report["eger_replay"] = {"deterministic": replay.run_replay().model_dump(mode="json")}
        for arm in results:
            replay_outputs = {}
            with model.disable_adapter() if arm == "base" else nullcontext():
                for start in range(0, len(replay_rows), args.batch_size):
                    batch = replay_rows[start:start + args.batch_size]
                    outputs, _ = generate(batch)
                    replay_outputs.update((row["input"], raw) for row, raw in zip(batch, outputs, strict=True))
            report["eger_replay"][arm] = replay_with_outputs(replay_outputs)
    with args.report.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--batch-size", type=int, choices=(1, 2, 3, 4, 5, 6), default=4)
    parser.add_argument("--split", choices=("dev", "test"), default="test")
    run(parser.parse_args())
