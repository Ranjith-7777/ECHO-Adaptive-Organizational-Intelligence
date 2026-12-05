"""Only the operator-selected pack bound to a passing evaluation may become active."""

from pathlib import Path

from .adaption_examples import load_examples, read_artifact


def passes(report):
    try:
        baseline, candidate = (report["arms"][key] for key in ("A", "D"))
        return bool(
            report.get("test_sha256") and report.get("cases", 0) >= 15
            and baseline["examples"] == candidate["examples"] == report["cases"]
            and candidate["cases_with_examples"] > 0
            and candidate["critical_evidence"]["f1"] > baseline["critical_evidence"]["f1"]
            and candidate["canonical_premise"]["f1"] >= baseline["canonical_premise"]["f1"]
            and candidate["raw_schema_valid_rows"] >= baseline["raw_schema_valid_rows"]
            and candidate["schema_valid_rows"] >= baseline["schema_valid_rows"]
            and candidate["true_abstentions"] >= baseline["true_abstentions"]
        )
    except (KeyError, TypeError):
        return False


def configured_pack(settings, model):
    if not settings.adaption_promotion_file:
        return None, ()
    manifest, _ = read_artifact(Path(settings.adaption_promotion_file))
    try:
        report, report_hash = read_artifact(Path(manifest["report"]))
        rows, pack_hash = load_examples(Path(manifest["pack"]))
        if (not rows or manifest["decision"] != "promoted" or manifest["model"] != report.get("model") or manifest["model"] != model
                or manifest["report_sha256"] != report_hash or manifest["pack_sha256"] != pack_hash
                or report["pack_sha256"] != pack_hash
                or manifest["version"] != pack_hash[:16] or not passes(report)):
            return None, ()
        return manifest, rows
    except (KeyError, TypeError, ValueError):
        return None, ()
