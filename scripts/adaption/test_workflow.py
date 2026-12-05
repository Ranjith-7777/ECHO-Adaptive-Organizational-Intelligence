import json
import unittest

from corpus import HOLDOUT, TRAIN
from dataset import build_rows, inspect_output, validate
from evaluate import score
from review_export import review


class DatasetTests(unittest.TestCase):
    def test_both_splits_validate(self):
        for split, examples, expected in [("train", TRAIN, 25), ("holdout", HOLDOUT, 15)]:
            self.assertEqual(validate(list(build_rows(examples, split)))["rows"], expected)

    def test_rejects_fabricated_quotes_and_values(self):
        source = "The archive accepts 12 connections."
        output = json.dumps({"premises": [{
            "key": "db.max_connections", "unit": "connections", "value": 13,
            "evidence_span": source,
        }]})
        _, quote_ok, canonical_ok, _, _ = inspect_output(source, output)
        self.assertTrue(quote_ok)
        self.assertFalse(canonical_ok)
        _, quote_ok, _, _, _ = inspect_output(source, output.replace("archive", "library"))
        self.assertFalse(quote_ok)

    def test_canonical_rate_compares_in_registry_units(self):
        row = next(row for row in build_rows(HOLDOUT, "holdout") if row["scenario"] == "canonical-unit")
        self.assertEqual(score([row], [row])["canonical_premise"]["tp"], 1)
        prediction = json.loads(row["output"])
        prediction["premises"][0].update(value=780, unit="requests/minute")
        metrics = score([{"example_id": row["example_id"], "output": json.dumps(prediction)}], [row])
        self.assertEqual(metrics["canonical_premise"]["tp"], 0)
        self.assertEqual(metrics["canonical_premise"]["fn"], 1)
        self.assertEqual(metrics["canonical_valid_rows"], 0)

    def test_invalid_output_counts_as_missed_evidence(self):
        rows = list(build_rows(HOLDOUT, "holdout"))
        predictions = [{"example_id": row["example_id"], "output": None} for row in rows]
        metrics = score(predictions, rows)
        self.assertEqual(metrics["schema_valid_rows"], 0)
        self.assertGreater(metrics["critical_evidence"]["fn"], 0)

    def test_export_reformats_equivalent_premise_and_rejects_missing_mechanism(self):
        rows = {row["example_id"]: row for row in build_rows(TRAIN, "train")}
        capacity = rows["train-05"]
        quote = json.loads(capacity["output"])["premises"][0]["evidence_span"]
        raw = json.dumps({"db.max_connections": {"value": "216 connections", "evidence_span": quote}})
        output, reason, formats = review({"enhanced": raw}, capacity, "enhanced")
        self.assertIsNone(reason)
        self.assertEqual(output["premises"][0]["value"], 216)
        self.assertIn("normalized_keyed_premises", formats)
        _, reason, _ = review({"enhanced": "{}"}, rows["train-16"], "enhanced")
        self.assertEqual(reason, "disagrees_with_reviewed_targets")

    def test_export_does_not_promote_uncertainty_to_an_approved_budget(self):
        row = next(item for item in build_rows(TRAIN, "train") if item["example_id"] == "train-09")
        raw = {"budget.monthly_cap": {"value": "9100 USD/month", "evidence_span": row["input"]}}
        _, reason, _ = review({"enhanced": raw}, row, "enhanced")
        self.assertEqual(reason, "disagrees_with_reviewed_targets")


if __name__ == "__main__":
    unittest.main()
