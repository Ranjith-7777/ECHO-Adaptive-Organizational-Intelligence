import copy
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from dataset import read_rows, sha
from echo1k_corpus import KINDS, build, validate_case
from echo1k_diagnose import materialize, parse_fields, sanitize, source_excerpts
from echo1k_eval import FROZEN, RUNTIME, frozen_gold, local_provider, predict, summarize, unsupported
from echo1k_registry import decide, eligibility, initial
from echo1k_training import CONFIG, authorize, download, launch, plan, upload, write_new
from app.generation import Extraction


class CorpusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.bundle = Path(cls.temp.name) / "frozen"
        cls.manifest = build(cls.bundle)

    def test_reproducible_bundle_and_partition_boundaries(self):
        self.assertEqual(self.manifest, json.loads(FROZEN.read_text(encoding="utf-8")))
        self.assertEqual(self.manifest["splits"]["train"]["mechanisms"], dict(zip(KINDS, [180] * 5 + [300])))
        self.assertGreater(self.manifest["audit"]["near_duplicates"], 0)
        train, dev, test = [frozen_gold(self.bundle, split)[0] for split in ("train", "dev", "test")]
        self.assertEqual([len(rows) for rows in (train, dev, test)], [1200, 60, 60])
        for field in ("family", "paraphrase_group", "input"):
            sets = [{row[field] for row in rows} for rows in (train, dev, test)]
            self.assertFalse(sets[0] & sets[1] or sets[0] & sets[2] or sets[1] & sets[2])
        uploaded = read_rows(self.bundle / "train.instruction.jsonl")
        self.assertEqual(len(uploaded), 1200)
        for gold, row in zip(train, uploaded):
            self.assertEqual(set(row), {"prompt", "completion"})
            self.assertEqual(row["completion"], gold["output"])
            self.assertEqual(json.loads(row["prompt"].split("\n\nInput:\n", 1)[1])["document"], gold["input"])

    def test_invalid_evidence_scope_premise_and_negative_are_rejected(self):
        rows, _ = frozen_gold(self.bundle, "dev")
        sample = next(row for row in rows if row["mechanism"] == "rewind" and
                      type(json.loads(row["output"])["premises"][0]["value"]) is int)
        for field, replacement in (("key", "legacy.api_limit"), ("value", 9000001),
                                   ("unit", "eggs"), ("evidence_span", "invented source statement")):
            raw = json.loads(sample["output"])
            raw["premises"][0][field] = replacement
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_case({**sample, "output": json.dumps(raw)})
        for changes in ({"scope": "unauthorized site"}, {"cutoff": "1900-01-01"}):
            with self.assertRaises(ValueError):
                validate_case({**sample, **changes})
        negative = next(row for row in rows if row["mechanism"] == "negative")
        with self.assertRaises(ValueError):
            validate_case({**negative, "explicit_uncertainty": None})

    def test_eval_fallback_and_source_isolation(self):
        rows, _ = frozen_gold(self.bundle, "dev")
        sample = rows[0]
        runner = MagicMock(model=RUNTIME)
        runner.complete.return_value = '{"problem":{"text":"fabricated","evidence_span":"fabricated evidence"}}'
        result = predict(runner, sample, "B", ())
        self.assertTrue(result["fallback"])
        self.assertEqual(result["output"], "{}")
        self.assertEqual(result["unsupported_claims"], 1)
        self.assertEqual(json.loads(runner.complete.call_args.kwargs["user"]), {"document": sample["input"]})
        self.assertEqual(unsupported(Extraction(), sample["input"]), (0, 0))
        with self.assertRaises(ValueError):
            local_provider("https://example.com/v1", RUNTIME, ollama=False, timeout=1)

    def test_experimental_validation_keeps_grounded_siblings(self):
        source = "The owner may sign only if the reviewer signs first."
        fact = {"text": source, "evidence_span": source}
        parsed = parse_fields(json.dumps({
            "title": "Extraction", "dependencies": [fact, {"text": "incomplete"}],
            "requirements": [{"text": "Fabricated", "evidence_span": "Not in the source."}],
            "date_evidence": "2026-12-05",
        }))
        accepted = sanitize(parsed, source)
        self.assertEqual(len(accepted.dependencies), 1)
        self.assertFalse(accepted.requirements)
        self.assertIsNone(accepted.date_evidence)
        self.assertIsNone(parse_fields("[]"))

    def test_indexed_evidence_is_resolved_from_source_only(self):
        source = "Reviewer: A rollback owner is required.\n> Review the request."
        excerpts = source_excerpts(source)
        raw = materialize('{"requirements":[1,999,true]}', excerpts)
        self.assertEqual(json.loads(raw), {"requirements": [
            {"text": "A rollback owner is required.", "evidence_span": "A rollback owner is required."},
        ]})
        with self.assertRaises(ValueError):
            materialize('{"requirements":[999]}', excerpts)
        focused = materialize('{"kind":"requirement","requirements":[1],"decisions":[2]}',
                              excerpts, focused=True)
        self.assertEqual(focused, raw)

    def test_abstention_summary_distinguishes_fallback_and_nonempty_grounding(self):
        source = "A rollback owner is required."
        fact = {"text": source, "evidence_span": source}
        target = json.dumps({"requirements": [fact]})
        gold = [
            {"example_id": "p", "mechanism": "blindspot", "input": source, "output": target},
            {"example_id": "n", "mechanism": "negative", "input": "A suggestion.", "output": "{}"},
        ]
        rows = [
            {"example_id": "p", "output": target, "unsupported_claims": 0, "measurable_claims": 1,
             "raw_schema_valid": True, "provider_failed": False, "fallback": False},
            {"example_id": "n", "output": "{}", "unsupported_claims": 0, "measurable_claims": 0,
             "raw_schema_valid": False, "provider_failed": False, "fallback": True},
        ]
        result = summarize(rows, gold)
        self.assertEqual(result["positive_exact_match_coverage"], 1)
        self.assertEqual(result["grounded_nonempty_rows"], 1)
        self.assertEqual(result["true_abstentions"], 1)
        self.assertEqual(result["true_abstentions_without_fallback"], 0)

    def test_binding_and_approval_before_sdk_calls(self):
        details = plan(self.bundle)
        with patch("echo1k_training.sdk") as client:
            with self.assertRaises(ValueError):
                upload(SimpleNamespace(approve_upload=False, sha256=details["training_sha256"]), details)
            with self.assertRaises(ValueError):
                launch(SimpleNamespace(approve_training=True, ack_no_provider_cap=False, max_credits=9), details)
            client.assert_not_called()
        details["dataset_id"] = "fixture-dataset"
        quote = {**details, "quoted_credits": 80, "provider_quote_reference": "fixture",
                 "expires_at": "2026-12-06T00:00:00+00:00"}
        now = datetime(2026, 12, 5, tzinfo=timezone.utc)
        self.assertEqual(authorize(quote, details, 100, now), 80)
        for altered, limit in (({"dataset_id": "other"}, 100), ({}, 20),
                               ({"expires_at": "2026-12-04T00:00:00+00:00"}, 100)):
            with self.assertRaises(ValueError):
                authorize({**quote, **altered}, details, limit, now)

    def test_one_sdk_launch_and_receipt_reuse(self):
        with TemporaryDirectory() as folder:
            bundle = Path(folder)
            details = {**plan(self.bundle), "dataset_id": "fixture-dataset"}
            write_new(bundle / "upload-receipt.json", details)
            quote = bundle / "quote.json"
            write_new(quote, {**details, "quoted_credits": 80, "provider_quote_reference": "fixture",
                              "expires_at": "2099-01-01T00:00:00+00:00"})
            args = SimpleNamespace(approve_training=True, ack_no_provider_cap=True,
                                   max_credits=100, bundle=bundle, quote=quote)
            with patch("echo1k_training.sdk") as factory:
                client = factory.return_value.__enter__.return_value
                client.datasets.get_status.return_value = SimpleNamespace(status="succeeded", row_count=1200)
                client.autoscientist.create.return_value = SimpleNamespace(id="fixture-experiment", status="pending")
                first = launch(args, details)
                second = launch(args, details)
                self.assertEqual(first, second)
                self.assertEqual(first["experiment_id"], "fixture-experiment")
                client.autoscientist.create.assert_called_once()
                self.assertEqual(client.autoscientist.create.call_args.kwargs["augmentation_domain_rows"], 0)

    def test_checkpoint_download_binds_archive_and_provider_run(self):
        with TemporaryDirectory() as folder:
            bundle = Path(folder)
            archive = bundle / "example.tgz"
            receipt = {"experiment_id": "fixture-run", "dataset_id": "fixture-dataset",
                       "training_sha256": "training-fixture", "config_sha256": "plan-fixture"}
            write_new(bundle / "training-receipt.json", receipt)
            args = SimpleNamespace(bundle=bundle, archive=archive)
            with patch("echo1k_training.sdk") as factory:
                client = factory.return_value.__enter__.return_value
                client.autoscientist.get.return_value = SimpleNamespace(
                    id="fixture-run", dataset_id="other-dataset", model=CONFIG["model"],
                    status="succeeded", download_available=True,
                )
                with self.assertRaises(ValueError):
                    download(args)
                client.autoscientist.with_streaming_response.download.assert_not_called()
                client.autoscientist.get.return_value.dataset_id = "fixture-dataset"
                response = client.autoscientist.with_streaming_response.download.return_value.__enter__.return_value
                response.iter_bytes.return_value = iter((b"check", b"point"))
                exported = download(args)
                self.assertEqual(archive.read_bytes(), b"checkpoint")
                self.assertEqual(exported, {**receipt, "model": CONFIG["model"], "checkpoint_sha256": sha(archive)})


class RegistryTests(unittest.TestCase):
    def test_promotion_gates_and_rollback(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            artifact = root / "checkpoint"
            artifact.write_bytes(b"fixture")
            metrics = {"examples": 60, "provider_failures": 0, "schema_valid_rows": 58,
                       "true_abstentions": 13, "unsupported_claim_rate": .1,
                       "critical_evidence": {"f1": .5}, "canonical_premise": {"f1": .5}}
            arms = {arm: {**metrics, "model": model}
                    for arm, model in zip("ABCD", (RUNTIME, RUNTIME, "base", "trained"))}
            arms["D"]["critical_evidence"] = {"f1": .6}
            frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
            report = {"split": "test", "complete_split": True, "cases": 60, "arms": arms,
                      "split_sha256": frozen["splits"]["test"]["sha256"], "checkpoint_sha256": sha(artifact)}
            for changes in ({"split": "dev"}, {"complete_split": False}, {"checkpoint_sha256": "unknown"}):
                with self.assertRaises(ValueError):
                    eligibility({**report, **changes}, artifact)
            regressed = copy.deepcopy(report)
            regressed["arms"]["D"]["schema_valid_rows"] = 57
            with self.assertRaises(ValueError):
                eligibility(regressed, artifact)
            path = root / "report.json"
            write_new(path, report)
            receipt = root / "checkpoint-receipt.json"
            source = {"checkpoint_sha256": sha(artifact), "training_sha256": frozen["training_artifact_sha256"],
                      "model": "Qwen/Qwen3-4B-Base", "experiment_id": "fixture", "dataset_id": "fixture",
                      "config_sha256": "fixture"}
            write_new(receipt, {**source, "checkpoint_sha256": "different checkpoint"})
            with self.assertRaises(ValueError):
                decide(initial(), "promote", "Reviewer", report_path=path, checkpoint=artifact,
                       checkpoint_receipt=receipt)
            receipt.unlink()
            write_new(receipt, source)
            state = decide(initial(), "promote", "Reviewer", report_path=path, checkpoint=artifact,
                           checkpoint_receipt=receipt)
            self.assertEqual(state["promoted"], "echo1k-lora-v1")
            state = decide(state, "rollback", "Reviewer")
            self.assertEqual(state["promoted"], "ollama-runtime-v1")
            self.assertEqual(state["configurations"]["echo1k-lora-v1"]["status"], "rolled back")
