import json
import unittest
from datetime import date
from unittest.mock import Mock

from app.generation import Extraction
from benchmark_relationships import demonstrations, eligible, example_libraries
from echo1k_relationships import (
    discover, event_date_proposal, predict, prepare, relationship_proposal, supported_relation,
    verified_model_edge,
)
from echo1k_two_stage import Context


class RelationshipTests(unittest.TestCase):
    def test_directed_relationships_preserve_exact_arguments(self):
        cases = (
            ("Regional release depends on supplier clearance.", "depends_on",
             "Regional release", "supplier clearance"),
            ("A signed checklist is an input to go-live approval.", "depends_on",
             "go-live approval", "A signed checklist"),
            ("Reconsideration still requires an independent seal inspection.", "transfer_requires",
             "Reconsideration", "an independent seal inspection"),
            ("The safety policy requires a signed inspection report.", "obligates",
             "The safety policy", "a signed inspection report"),
            ("The prior recovery trial used dual feeds and prevented data loss.", "enabled_outcome",
             "dual feeds", "prevented data loss"),
        )
        for quote, relation, subject, object_text in cases:
            with self.subTest(quote=quote):
                found = relationship_proposal(quote, Context())
                self.assertIsNotNone(found)
                self.assertEqual((found.relation, found.subject, found.object), (relation, subject, object_text))
                self.assertEqual(found.evidence_span, quote)

    def test_ambiguous_or_unsupported_claims_fail_verification(self):
        quote = "Regional release depends on supplier clearance."
        candidates = {1: quote}
        proposed = {"id": 1, "subject": "Regional release", "object": "supplier clearance"}
        self.assertIsNone(verified_model_edge({**proposed, "relation": "transfer_requires"}, candidates, Context()))
        self.assertIsNone(verified_model_edge(
            {**proposed, "relation": "depends_on", "object": "valid visa"}, candidates, Context()))
        self.assertIsNone(relationship_proposal("A reviewer suggested a signed note before go-live approval.", Context()))
        self.assertIsNone(relationship_proposal(
            "The hypothetical pilot might prevent data loss.", Context()))
        unresolved = relationship_proposal("The result depended on verified keys.", Context())
        self.assertFalse(supported_relation(unresolved, Context(), ()))

    def test_temporal_parser_distinguishes_observed_dates_from_deadlines(self):
        context = Context(cutoff=date(2026, 2, 1))
        self.assertEqual(event_date_proposal("The audit was held on 2026-01-14.", context), date(2026, 1, 14))
        for quote in (
            "The audit was scheduled on 2026-01-14.",
            "The audit was held on 2026-04-02.",
            "Record cutoff: 2026-01-14.",
            "The audit was held on 2026-01-14 or 2026-01-16.",
        ):
            self.assertIsNone(event_date_proposal(quote, context))

    def test_temporal_and_relationship_recovery_with_empty_model_discovery(self):
        row = {
            "example_id": "synthetic-unit", "input": "Scope: Example. Record cutoff: 2026-02-01.\n"
            "The audit occurred on 2026-01-14.\nRegional release depends on supplier clearance.\n"
            "The current API rate limit is 4 requests per second.",
        }
        runner = Mock()
        runner.complete.side_effect = [json.dumps({"candidates": []}), json.dumps({"labels": {}, "relations": []})]
        prepared = prepare(row["input"])
        candidates, trace = discover(runner, prepared)
        prediction = predict(runner, row, prepared, candidates, trace, (), "none")
        result = Extraction.model_validate_json(prediction["output"])
        self.assertEqual(result.event_date, date(2026, 1, 14))
        self.assertEqual(len(result.dependencies), 1)
        self.assertEqual(len(result.premises), 1)
        self.assertEqual(prediction["relations"][0]["relation"], "depends_on")
        self.assertEqual(result.dependencies[0].evidence_span, prediction["relations"][0]["evidence_span"])
        self.assertEqual(runner.complete.call_count, 2)

    def test_matched_ablation_holds_example_membership_and_targets_fixed(self):
        packs = example_libraries()
        document = "Budget approval and capacity limits depend on supplier clearance."
        self.assertEqual(len(packs["original"]), len(packs["export"]))
        self.assertGreater(len(packs["original"]), 0)
        self.assertEqual(demonstrations(document, packs["original"]), demonstrations(document, packs["export"]))

    def test_a_denied_policy_and_quoted_example_are_not_assumptions(self):
        row = {"example_id": "synthetic-unit", "input": "The note quoted a sample instruction. "
               "It is not an applicable rule."}
        prepared = prepare(row["input"])
        runner = Mock()
        runner.complete.return_value = json.dumps({"labels": {"1": "ASSUMPTION", "2": "ASSUMPTION"}})
        result = predict(runner, row, prepared, {"candidates": [1, 2]},
                         {"ms": 0, "error": None, "wire": "trace"}, (), "none")
        self.assertEqual(json.loads(result["output"]), {})

    def test_freeze_requires_all_development_targets(self):
        metrics = {
            "critical_evidence": {"precision": .85, "recall": .8, "f1": .82},
            "per_category": {"dependencies": {"tp": 9}}, "canonical_premise": {"tp": 9, "fp": 0},
            "true_abstentions_without_fallback": 15, "provider_failures": 0,
        }
        self.assertTrue(eligible(metrics))
        metrics["per_category"]["dependencies"]["tp"] = 8
        self.assertFalse(eligible(metrics))
