import json
import unittest
from unittest.mock import Mock

from app.generation import Extraction, canonical_premise
from benchmark_two_stage import classification_metrics
from echo1k_two_stage import Context, classification_issue, emit, index_source, predict_pair, propose_premises


class PremiseTests(unittest.TestCase):
    def test_literal_value_units_and_policy(self):
        cases = (
            ("The approved budget cap is USD 1,469 per month.", ("budget.monthly_cap", 1469, "USD/month")),
            ("The API rate limit is 5 requests per second.", ("api.rate_limit", 300, "requests/minute")),
            ("Managed services are prohibited for the rollout.", ("cloud.managed_services_allowed", False, None)),
            ("The service now runs 8 replicas.", ("service.replica_count", 8, "replicas")),
        )
        for source, expected in cases:
            with self.subTest(source=source):
                items = propose_premises(source, Context())
                self.assertEqual([canonical_premise(item) for item in items], [expected])

    def test_unrelated_speculative_future_and_other_scope_are_rejected(self):
        context, _ = index_source("Scope: Example, site 2, resource=gate, environment: prod. "
                                  "Record cutoff: 2026-01-01.\nA note.")
        for source in (
            "The exercise includes 40 connections.",
            "Finance might approve a monthly budget cap of 40 USD per month.",
            "On 2026-01-02, finance approved a monthly budget cap of 40 USD per month.",
            "The database ceiling at site 1 is 40 connections.",
            "The rate limit for resource: api is 40 requests per minute.",
            "The API rate limit in environment=stage is 40 requests per minute.",
            "The draft estimate is 40 USD per month.",
            "The former budget cap was 40 USD per month.",
            "The database ceiling is -40 connections.",
        ):
            with self.subTest(source=source):
                self.assertFalse(propose_premises(source, context))

    def test_model_resolves_only_an_offered_premise_key(self):
        quote = "The approved budget cap and projected monthly cost are listed as 1,200 USD per month."
        options = {1: propose_premises(quote, Context())}
        self.assertEqual({item.key for item in options[1]}, {"budget.monthly_cap", "proposal.monthly_cost"})
        staged = {"ambiguous_premises": {"1": "budget.monthly_cap"}}
        result, _ = emit(staged, {}, options, Context(), deterministic=True)
        self.assertEqual(canonical_premise(result.premises[0]), ("budget.monthly_cap", 1200, "USD/month"))
        staged["ambiguous_premises"]["1"] = "db.max_connections"
        result, rejected = emit(staged, {}, options, Context(), deterministic=True)
        self.assertFalse(result.premises)
        self.assertEqual(rejected[0]["reason"], "ambiguous_key_or_value")


class TwoStageTests(unittest.TestCase):
    def test_context_and_outcome_require_evidence_of_the_asserted_kind(self):
        context = Context()
        self.assertEqual(classification_issue("CONTEXT", "No ceiling has been established.", context),
                         "no_transfer_context")
        self.assertIsNone(classification_issue(
            "CONTEXT", "The receiving team has supplied no evidence of a named owner.", context))
        self.assertEqual(classification_issue("OUTCOME", "The change is expected to restore service.", context),
                         "expected_not_observed")

    def test_scoped_classification_and_shared_model_calls(self):
        source = (
            "Scope: Nexus, site 2. Record cutoff: 2026-02-01. Fictional exercise.\n"
            "Record 1 | Finance rejected the backup proposal.\n"
            "Record 2 | The simulation showed immediate recovery.\n"
            "Record 3 | Auditors must verify the rollback owner.\n"
            "Record 4 | The API rate limit is 5 requests per second."
        )
        _, excerpts = index_source(source)
        self.assertEqual(len(excerpts), 4)
        self.assertTrue(all(quote in source for quote in excerpts.values()))
        runner = Mock()
        runner.complete.side_effect = [
            json.dumps({"candidates": [1, 2, 3, 900]}),
            json.dumps({"labels": {"1": "FAILED", "2": "OUTCOME", "3": "RULE", "4": "RULE"}}),
        ]
        c, d = predict_pair(runner, {"input": source, "example_id": "synthetic-unit"})
        self.assertEqual(runner.complete.call_count, 2)
        classified = json.loads(runner.complete.call_args.kwargs["user"])
        self.assertEqual(set(classified["candidates"]), {"1", "2", "3"})
        c_result = Extraction.model_validate_json(c["output"])
        d_result = Extraction.model_validate_json(d["output"])
        self.assertFalse(c_result.actions)
        self.assertIsNone(c_result.outcome)
        self.assertEqual(len(c_result.requirements), 1)
        self.assertEqual(d_result.requirements, c_result.requirements)
        self.assertFalse(c_result.premises)
        self.assertEqual(canonical_premise(d_result.premises[0]), ("api.rate_limit", 300, "requests/minute"))
        self.assertEqual({item["reason"] for item in c["rejected"]}, {"non_observed_event"})

    def test_provider_error_does_not_count_as_abstention(self):
        runner = Mock()
        runner.complete.side_effect = RuntimeError("offline")
        c, d = predict_pair(runner, {"input": "Nothing was established.", "example_id": "synthetic-unit"})
        self.assertIsNone(c["output"])
        self.assertIsNone(d["output"])
        self.assertTrue(d["provider_failed"])

    def test_category_accuracy_penalizes_wrong_labels_on_real_quotes(self):
        quote = "An audit is required."
        fact = {"text": quote, "evidence_span": quote}
        gold = [{"example_id": "x", "input": quote, "output": json.dumps({"requirements": [fact]})}]
        rows = [{"example_id": "x", "output": json.dumps({"dependencies": [fact]})}]
        result = classification_metrics(rows, gold)
        self.assertEqual(result["label_set_accuracy_on_emitted_or_gold_spans"], {"correct": 0, "total": 1})
        self.assertEqual(result["wrong_label_sets_on_shared_spans"], 1)
