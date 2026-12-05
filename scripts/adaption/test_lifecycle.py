import contextlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from benchmark_adaptive import independent
from corpus import TRAIN
from dataset import build_rows, sha
from lifecycle import decide, main, version_candidates
from app.promotion import configured_pack


class LifecycleTests(unittest.TestCase):
    def test_versions_are_content_addressed_and_order_invariant(self):
        rows = list(build_rows(TRAIN, "train"))
        first = version_candidates(rows)
        self.assertEqual(first, version_candidates(list(reversed(rows)) + [rows[0]]))
        self.assertEqual(first[2], 25)
        with self.assertRaisesRegex(ValueError, "conflicting"):
            version_candidates(rows + [{**rows[0], "output":"{}"}])

    def test_test_sources_and_partial_quotes_stay_out_of_training(self):
        target = independent()[0]
        for text in (target["input"], target["input"][4:]):
            with self.assertRaisesRegex(ValueError, "evaluation"):
                version_candidates([{**target, "input": text}])

    def test_upload_and_spend_require_separate_approvals(self):
        for args in (["lifecycle", "upload", "0" * 64],
                     ["lifecycle", "launch", "0" * 64, "--max-credits", "1"]):
            with patch("sys.argv", args), patch("lifecycle.remote") as action, contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    main()
                action.assert_not_called()

    def test_manifest_rejects_regressions_and_checks_artifact_integrity(self):
        with TemporaryDirectory() as folder:
            pack = Path(folder) / "pack.json"
            evaluation = Path(folder) / "evaluation.json"
            output = Path(folder) / "promotion.json"
            pack.write_text(json.dumps({"schema_version": "echo-extraction-v3", "run_id": "synthetic-test",
                                        "examples": [{"row_id": "1", "source": "Test source.", "target": {},
                                                      "mechanism": "bridge"}]}), encoding="utf-8")
            baseline = {"examples": 15, "critical_evidence": {"f1": .4}, "canonical_premise": {"f1": .5},
                        "raw_schema_valid_rows": 15, "schema_valid_rows": 15, "true_abstentions": 4,
                        "cases_with_examples": 12}
            report = {"test_sha256": "synthetic-test", "pack_sha256": sha(pack), "model": "test",
                      "cases": 15, "arms": {"A": baseline, "D": {**baseline, "raw_schema_valid_rows": 14}}}
            evaluation.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "refused"):
                decide(pack, evaluation, output, promote=True, reason="Reviewer accepted.")
            report["arms"]["D"] = {**baseline, "critical_evidence": {"f1": .6}}
            evaluation.write_text(json.dumps(report), encoding="utf-8")
            decide(pack, evaluation, output, promote=True, reason="Reviewer accepted.")
            settings = SimpleNamespace(adaption_promotion_file=str(output))
            self.assertTrue(configured_pack(settings, "test")[0])
            self.assertIsNone(configured_pack(settings, "wrong-model")[0])
            manifest = json.loads(output.read_text())
            manifest["decision"] = "rejected"
            output.write_text(json.dumps(manifest), encoding="utf-8")
            self.assertIsNone(configured_pack(settings, "test")[0])
            manifest["decision"] = "promoted"
            output.write_text(json.dumps(manifest), encoding="utf-8")
            evaluation.write_text("{}", encoding="utf-8")
            self.assertIsNone(configured_pack(settings, "test")[0])
