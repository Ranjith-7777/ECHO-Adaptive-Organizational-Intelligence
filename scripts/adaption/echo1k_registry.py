"""Review and version extraction candidates without deploying them."""

import argparse
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
import json
import os

from dataset import sha
from echo1k_eval import ARMS, FROZEN, RUNTIME, checkpoint_sha


def initial():
    return {
        "version": 1, "promoted": "ollama-runtime-v1", "history": [],
        "configurations": {
            "ollama-runtime-v1": {"arm": "A", "model": RUNTIME, "provider": "ollama",
                                  "prompt": "original", "approval": "existing reference", "status": "promoted"},
            "selective-v1": {"arm": "B", "model": RUNTIME, "provider": "ollama",
                             "prompt": "reviewed selective examples with validation",
                             "approval": "existing opt-in", "status": "available"},
            "qwen-base-v1": {"arm": "C", "model": "Qwen/Qwen3-4B-Base", "provider": "openai_compatible",
                              "prompt": "original", "approval": "pending", "status": "pending"},
            "echo1k-lora-v1": {"arm": "D", "base_model": "Qwen/Qwen3-4B-Base",
                               "provider": "openai_compatible", "prompt": "original",
                               "approval": "pending", "status": "pending"},
        },
    }


def eligibility(report, checkpoint):
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))["splits"]["test"]
    if (report.get("split") != "test" or report.get("complete_split") is not True
            or report.get("split_sha256") != frozen["sha256"] or report.get("cases") != frozen["rows"]
            or report.get("checkpoint_sha256") != checkpoint_sha(checkpoint)):
        raise ValueError("Promotion requires the full frozen test report for this checkpoint.")
    arms = report.get("arms", {})
    if set(arms) != set(ARMS) or any(
        arm.get("examples") != frozen["rows"] or arm.get("provider_failures") != 0
        for arm in arms.values()
    ):
        raise ValueError("Promotion requires all four complete, successful paired arms.")
    if arms["A"]["model"] != RUNTIME or arms["B"]["model"] != RUNTIME or arms["C"]["model"] == arms["D"]["model"]:
        raise ValueError("Report model identities do not match the paired experiment.")
    candidate = arms["D"]
    for arm in ("A", "B", "C"):
        reference = arms[arm]
        for metric in ("critical_evidence", "canonical_premise"):
            value, floor = candidate[metric]["f1"], reference[metric]["f1"]
            if value is None or floor is None or not 0 <= floor <= value <= 1:
                raise ValueError(f"Candidate regresses on {metric} versus {arm}.")
        for metric in ("schema_valid_rows", "true_abstentions"):
            if not 0 <= reference[metric] <= candidate[metric] <= frozen["rows"]:
                raise ValueError(f"Candidate regresses on {metric} versus {arm}.")
        rate, reference_rate = candidate["unsupported_claim_rate"], reference["unsupported_claim_rate"]
        if rate is None or reference_rate is None or not 0 <= rate <= reference_rate <= 1:
            raise ValueError(f"Candidate regresses on unsupported claim rate versus {arm}.")
    if all(candidate[metric]["f1"] == arms["C"][metric]["f1"]
           for metric in ("critical_evidence", "canonical_premise")):
        raise ValueError("Require a measured evidence or premise F1 improvement versus the candidate base.")
    return candidate


def decide(state, action, reviewer, *, report_path=None, checkpoint=None, checkpoint_receipt=None):
    if not reviewer.strip():
        raise ValueError("Record the approving reviewer.")
    previous = state["promoted"]
    entries = state["configurations"]
    if action == "promote":
        report = json.loads(report_path.read_text(encoding="utf-8"))
        candidate = eligibility(report, checkpoint)
        receipt = json.loads(checkpoint_receipt.read_text(encoding="utf-8"))
        destination = "echo1k-lora-v1"
        base = entries[destination]["base_model"]
        frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
        if (receipt.get("checkpoint_sha256") != report["checkpoint_sha256"]
                or receipt.get("training_sha256") != frozen["training_artifact_sha256"]
                or receipt.get("model") != base or not receipt.get("experiment_id") or not receipt.get("dataset_id")):
            raise ValueError("A matching AutoScientist checkpoint receipt is required.")
        if entries[destination]["approval"] != "pending":
            raise ValueError("This version has already been reviewed. Use a new version for a later checkpoint.")
        entries[destination].update(
            model=candidate["model"], approval="approved", reviewer=reviewer,
            checkpoint_sha256=report["checkpoint_sha256"], report_sha256=sha(report_path),
            checkpoint_receipt_sha256=sha(checkpoint_receipt), experiment_id=receipt["experiment_id"],
            dataset_id=receipt["dataset_id"], train_config_sha256=receipt["config_sha256"],
            base_served_model=report["arms"]["C"]["model"],
            test_sha256=report["split_sha256"], evaluation=candidate,
        )
    elif action == "rollback":
        if not state["history"] or state["history"][-1]["action"] != "promote":
            raise ValueError("There is no active promotion to roll back.")
        destination = state["history"][-1]["from"]
        if entries[destination]["approval"] not in ("approved", "existing reference"):
            raise ValueError("Rollback destination lacks approval.")
    else:
        raise ValueError("Unknown registry decision.")
    entries[previous]["status"] = "available" if action == "promote" else "rolled back"
    entries[destination]["status"] = "promoted"
    state["promoted"] = destination
    state["version"] += 1
    state["history"].append({"action": action, "from": previous, "to": destination, "reviewer": reviewer,
                             "at": datetime.now(timezone.utc).isoformat()})
    return state


def update(path, args):
    lock = path.with_suffix(path.suffix + ".lock")
    descriptor = os.open(lock, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    temporary = None
    try:
        state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else initial()
        state = decide(state, args.command, args.reviewer, report_path=getattr(args, "report", None),
                       checkpoint=getattr(args, "checkpoint", None),
                       checkpoint_receipt=getattr(args, "checkpoint_receipt", None))
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(json.dumps(state, indent=2) + "\n")
        temporary.replace(path)
        return state
    finally:
        if temporary:
            temporary.unlink(missing_ok=True)
        lock.unlink()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", required=True, type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("show")
    for action in ("promote", "rollback"):
        command = commands.add_parser(action)
        command.add_argument("--reviewer", required=True)
        command.add_argument("--approve", required=True, action="store_true")
        if action == "promote":
            command.add_argument("--report", required=True, type=Path)
            command.add_argument("--checkpoint", required=True, type=Path)
            command.add_argument("--checkpoint-receipt", required=True, type=Path)
    args = parser.parse_args()
    if args.command == "show":
        result = json.loads(args.registry.read_text(encoding="utf-8")) if args.registry.exists() else initial()
    else:
        result = update(args.registry, args)
    print(json.dumps(result, indent=2))
