"""Collect evidence for the existing dashboard experiment. No training calls."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import file_digest
import json
from pathlib import Path
import shutil
from statistics import mean
import tarfile

import zstandard
from adaption import APIConnectionError, APIStatusError

from adaptive_data import sdk
from echo1k_eval import BUNDLE, checkpoint_sha, frozen_gold
from echo1k_training import plan

RUN = "3845861a-9f43-49ee-8253-cb6c2e381727"
DATASET = "c4c33034-9eee-4d28-93fc-ec5f66f1d187"
BASE = "Qwen/Qwen3.5-2B"
MODEL = "adaption_qwen3_5_2b_echo_1k_66aa58324301_3845861a"
ARCHIVE_SHA256 = "84a8f780ed2b315c8e6324afeb5709280528f74e78a1e6b0cf11d6caf175ea79"
FILES = {"adapter_config.json", "adapter_model.safetensors", "trainer_state.json"}


def unpack(archive, output):
    output.mkdir(exist_ok=True)
    seen = set()
    with archive.open("rb") as raw, zstandard.ZstdDecompressor().stream_reader(raw) as decoded:
        with tarfile.open(fileobj=decoded, mode="r|") as tar:
            for entry in tar:
                name = entry.name.removeprefix("./")
                if name not in FILES:
                    continue
                if not entry.isfile() or name in seen or not 0 < entry.size <= 100_000_000:
                    raise ValueError("Unexpected checkpoint member")
                seen.add(name)
                target = output / name
                with tar.extractfile(entry) as src:
                    if target.exists():
                        if file_digest(src, "sha256").hexdigest() != checkpoint_sha(target):
                            raise ValueError(f"Existing adapter member differs from the export: {name}")
                    else:
                        with target.open("xb") as dest:
                            shutil.copyfileobj(src, dest)
        while decoded.read(1024 * 1024):
            pass
    if seen != FILES:
        raise ValueError("Missing checkpoint member")
    from safetensors import safe_open

    with safe_open(output / "adapter_model.safetensors", framework="np") as weights:
        tensors = weights.keys()
        if not tensors or any(not weights.get_slice(key).get_shape() for key in tensors):
            raise ValueError("Invalid adapter tensors")
    return len(tensors)


def collect(bundle):
    frozen = plan(bundle)
    _, test_sha256 = frozen_gold(bundle, "test")
    archive = bundle / "3845861a-best.tgz"
    with sdk() as client:
        run = client.autoscientist.get(RUN)
        if (run.id, run.dataset_id, run.model) != (RUN, DATASET, BASE):
            raise ValueError("Provider run identity mismatch")
        dataset = client.datasets.get(DATASET)
        with client.datasets.with_streaming_response.download(DATASET, file_format="jsonl") as response:
            remote_rows = [json.loads(line) for line in response.read().splitlines() if line.strip()]
        credits = client.datasets.get_preprocessing_credits(
            "45a5a31e-512d-4b5c-bfff-54ed75e2c2c6"
        ).available_credits
        if run.status != "succeeded" or not run.download_available:
            raise ValueError(f"Checkpoint unavailable. Provider status is {run.status}.")
        if not archive.exists():
            partial = archive.with_suffix(".partial")
            with client.autoscientist.with_streaming_response.download(RUN) as response:
                with partial.open("xb") as stream:
                    for chunk in response.iter_bytes():
                        stream.write(chunk)
                length = response.headers.get("content-length")
                if length and partial.stat().st_size != int(length):
                    raise ValueError("Incomplete checkpoint download")
            partial.rename(archive)
    archive_sha256 = checkpoint_sha(archive)
    if archive_sha256 != ARCHIVE_SHA256:
        raise ValueError("Export differs from the recorded ECHO-Adapt v1 checkpoint")
    adapter = bundle / "3845861a-adapter"
    tensor_count = unpack(archive, adapter)
    config = json.loads((adapter / "adapter_config.json").read_text(encoding="utf-8"))
    trainer = json.loads((adapter / "trainer_state.json").read_text(encoding="utf-8"))
    if (config["peft_type"], config["r"], config["lora_alpha"]) != (
        "LORA", run.best_hyperparams.lora_r, run.best_hyperparams.lora_alpha
    ):
        raise ValueError("Exported adapter does not match provider hyperparameters")
    with (bundle / "train.instruction.jsonl").open(encoding="utf-8") as stream:
        rows = [json.loads(line) for line in stream]
    original_counts = Counter((row["original_prompt"], row["original_completion"]) for row in remote_rows)
    local_counts = Counter((row["prompt"], row["completion"]) for row in rows)
    if original_counts != local_counts or dataset.row_count != len(rows):
        raise ValueError("Provider dataset export differs from the frozen upload")
    populated = {
        key: sum(isinstance(row.get(key), str) and bool(row[key].strip()) for row in remote_rows)
        for key in ("original_prompt", "original_completion", "enhanced_prompt", "enhanced_completion")
    }
    counts = {}
    for key in ("prompt", "completion"):
        lengths = [len(row[key].split()) for row in rows]
        counts[key] = {"min": min(lengths), "mean": round(mean(lengths), 2),
                       "max": max(lengths), "empty": lengths.count(0)}
    history = [{key: item[key] for key in ("step", "epoch", "loss", "eval_loss",
                                          "learning_rate", "grad_norm", "train_loss") if key in item}
               for item in trainer["log_history"]]
    return {
        "run_id": RUN, "dataset_id": DATASET, "model": MODEL, "base_model": BASE,
        "status": run.status, "completed_at": run.model_dump(mode="json")["completed_at"],
        "observed_at": datetime.now(timezone.utc).isoformat(), "credits_available": credits,
        "rows": dataset.row_count, "dataset_status": dataset.status,
        "training_sha256": frozen["training_sha256"], "word_counts": counts,
        "test_sha256": test_sha256,
        "dataset_export": {"exact_original_pairs_match": True, "populated_rows": populated},
        "dataset_column_mapping": dataset.configured_column_mapping,
        "column_mapping": run.column_mapping.model_dump(exclude_none=True),
        "iterations_completed": run.iterations_completed, "max_iterations": run.max_iterations,
        "best_win_rate": run.best_win_rate, "target_win_rate": run.target_win_rate,
        "hyperparameters": run.best_hyperparams.model_dump(exclude_none=True),
        "global_step": trainer["global_step"], "history": history,
        "checkpoint": {"format": "Zstandard tar / PEFT LoRA SafeTensors",
                       "sha256": archive_sha256, "bytes": archive.stat().st_size,
                       "adapter_sha256": checkpoint_sha(adapter / "adapter_model.safetensors"),
                       "tensor_count": tensor_count, "training_base": config["base_model_name_or_path"],
                       "training_base_revision": config["revision"]},
    }


def training_figure(report, destination):
    from matplotlib import pyplot as plt

    figure, axes = plt.subplots(2, 2, figsize=(10, 5.8), layout="constrained")
    for ax, (key, title) in zip(axes.flat, (
        ("loss", "Training loss"), ("eval_loss", "Validation loss"),
        ("learning_rate", "Learning rate"), ("grad_norm", "Gradient norm"),
    ), strict=True):
        points = [(row["step"], row[key]) for row in report["history"] if key in row]
        steps, values = zip(*points, strict=True)
        ax.plot(steps, values, color="#1d5c91", linewidth=1.8, marker="o" if key == "eval_loss" else None)
        ax.set(title=title, xlabel="Global step", xlim=(0, report["global_step"] + 1))
        ax.grid(alpha=.2)
        ax.spines[["top", "right"]].set_visible(False)
        if key == "learning_rate":
            ax.ticklabel_format(axis="y", style="sci", scilimits=(0, 0))
    figure.suptitle("ECHO-Adapt v1 · AutoScientist checkpoint diagnostics", fontsize=16)
    figure.savefig(destination, dpi=160)
    plt.close(figure)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, default=BUNDLE)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--figure", type=Path)
    args = parser.parse_args()
    try:
        report = collect(args.bundle)
    except (APIStatusError, APIConnectionError) as error:
        status = getattr(error, "status_code", "connection failure")
        raise SystemExit(f"Adaption evidence request failed: {status}") from None
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if args.figure:
        training_figure(report, args.figure)
