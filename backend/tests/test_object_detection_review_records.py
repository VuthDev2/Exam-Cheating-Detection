import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

BACKEND_DIR = Path(__file__).resolve().parent.parent
BENCHMARKS_DIR = BACKEND_DIR / "benchmarks"
if str(BENCHMARKS_DIR) not in sys.path:
    sys.path.insert(0, str(BENCHMARKS_DIR))

import rt7c_review_records as rr  # noqa: E402
from validate_rt7c_review_records import validate  # noqa: E402


class ReviewRecordsTest(unittest.TestCase):
    def setUp(self):
        self.manifest = rr.load_manifest()
        self.records_doc = copy.deepcopy(rr.load_records())
        self.manifest_fixture = self.manifest["fixtures"][0]
        self.fixture_id = self.manifest_fixture["id"]
        self.sequence = self.manifest["sequences"][0]
        self.sequence_id = self.sequence["id"]

    def _write_and_validate(self, records_doc):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            manifest_path = tmp_path / "manifest.json"
            records_path = tmp_path / "review_records.json"
            manifest_path.write_text(json.dumps(self.manifest))
            records_path.write_text(json.dumps(records_doc))
            return validate(manifest_path, records_path)

    def test_repository_review_records_are_valid(self):
        self.assertEqual(validate(), [])

    def test_every_fixture_and_sequence_has_pending_record(self):
        records = self.records_doc["records"]
        self.assertEqual(len(records), 71)
        for entry_id, record in records.items():
            self.assertEqual(record["decision"], "pending_review", entry_id)
            self.assertIsNone(record["reviewed_at"], entry_id)
            self.assertIsNone(record["reviewer_reference"], entry_id)

    def test_unknown_review_id_fails_validation(self):
        self.records_doc["records"]["not-a-fixture-id"] = rr.make_record(
            self.manifest_fixture, "image"
        )
        self.records_doc["records"]["not-a-fixture-id"]["id"] = "not-a-fixture-id"
        errors = self._write_and_validate(self.records_doc)
        self.assertTrue(any("not-a-fixture-id" in error for error in errors))

    def test_missing_review_record_fails_validation(self):
        del self.records_doc["records"][self.fixture_id]
        errors = self._write_and_validate(self.records_doc)
        self.assertTrue(any("missing review record" in error for error in errors))

    def test_non_pending_decision_requires_reviewer_reference(self):
        with self.assertRaises(ValueError):
            rr.apply_review_update(
                self.records_doc,
                self.manifest,
                self.fixture_id,
                {
                    "decision": "rejected",
                    "reviewer_reference": "",
                    "confirm_approval": False,
                },
            )

    def test_approval_requires_explicit_confirmation(self):
        with self.assertRaises(ValueError):
            rr.apply_review_update(
                self.records_doc,
                self.manifest,
                self.fixture_id,
                {
                    "decision": "approved",
                    "reviewer_reference": "reviewer-ref-1",
                    "verified_labels": list(
                        self.manifest_fixture["expected_labels"]
                    ),
                    "verified_object_count": dict(
                        self.manifest_fixture["expected_counts"]
                    ),
                    "confirm_approval": False,
                },
            )
        updated = rr.apply_review_update(
            self.records_doc,
            self.manifest,
            self.fixture_id,
            {
                "decision": "approved",
                "reviewer_reference": "reviewer-ref-1",
                "verified_labels": list(
                    self.manifest_fixture["expected_labels"]
                ),
                "verified_object_count": dict(
                    self.manifest_fixture["expected_counts"]
                ),
                "confirm_approval": True,
            },
        )
        self.assertEqual(updated["decision"], "approved")
        self.assertTrue(updated["approval_confirmation"])
        self.assertIsNotNone(updated["reviewed_at"])
        subset = rr.approved_evaluation_subset(
            self.manifest, self.records_doc
        )
        self.assertEqual(
            [item["id"] for item in subset["fixtures"]], [self.fixture_id]
        )
        self.assertEqual(subset["sequences"], [])

    def test_rejected_and_uncertain_stay_out_of_approved_subset(self):
        for decision in ("rejected", "uncertain", "needs_correction"):
            rr.apply_review_update(
                self.records_doc,
                self.manifest,
                self.sequence_id,
                {
                    "decision": decision,
                    "reviewer_reference": "reviewer-ref-2",
                    "notes": "test decision",
                    "verified_labels": list(
                        self.sequence["expected_prohibited_labels"]
                    ),
                    "verified_object_count": {self.sequence["object"]: 1},
                    "sequence_checks": {
                        "frame_order_verified": True,
                        "visible_frames_verified": True,
                        "classification_verified": True,
                        "observed_visible_frames": list(
                            self.sequence["visible_frames"]
                        ),
                        "mismatch_notes": "",
                    },
                },
            )
            subset = rr.approved_evaluation_subset(
                self.manifest, self.records_doc
            )
            self.assertEqual(subset["sequences"], [])

    def test_sequence_approval_requires_sequence_checks(self):
        with self.assertRaises(ValueError):
            rr.apply_review_update(
                self.records_doc,
                self.manifest,
                self.sequence_id,
                {
                    "decision": "approved",
                    "reviewer_reference": "reviewer-ref-3",
                    "verified_labels": list(
                        self.sequence["expected_prohibited_labels"]
                    ),
                    "verified_object_count": {self.sequence["object"]: 1},
                    "sequence_checks": {
                        "frame_order_verified": True,
                        "visible_frames_verified": False,
                        "classification_verified": True,
                        "observed_visible_frames": list(
                            self.sequence["visible_frames"]
                        ),
                        "mismatch_notes": "",
                    },
                    "confirm_approval": True,
                },
            )

    def test_corrections_preserve_original_labels_in_history(self):
        original_manifest = copy.deepcopy(self.manifest)
        original_labels = list(self.manifest_fixture["expected_labels"])
        proposed = ["some other label"]
        updated = rr.apply_review_update(
            self.records_doc,
            self.manifest,
            self.fixture_id,
            {
                "decision": "needs_correction",
                "reviewer_reference": "reviewer-ref-4",
                "notes": "label looks wrong",
                "verified_labels": proposed,
                "verified_object_count": dict(
                    self.manifest_fixture["expected_counts"]
                ),
                "confirm_approval": False,
            },
        )
        self.assertEqual(updated["corrections"][0]["original_expected_labels"],
                         original_labels)
        self.assertEqual(updated["corrections"][0]["status"],
                         "proposed_pending_approval")
        confirm_history = [
            item for item in updated["history"]
            if item.get("original_expected_labels") == original_labels
        ]
        self.assertTrue(confirm_history)
        self.assertEqual(self.manifest, original_manifest)

        rr.apply_review_update(
            self.records_doc,
            self.manifest,
            self.fixture_id,
            {
                "decision": "needs_correction",
                "reviewer_reference": "reviewer-ref-4",
                "notes": "label looks wrong",
                "verified_labels": proposed,
                "verified_object_count": dict(
                    self.manifest_fixture["expected_counts"]
                ),
                "approve_correction": True,
                "confirm_approval": False,
            },
        )
        self.assertEqual(
            updated["corrections"][0]["status"], "reviewer_confirmed"
        )
        self.assertEqual(
            updated["corrections"][0]["original_expected_labels"],
            original_labels,
        )
        self.assertEqual(self.manifest, original_manifest)

    def test_validator_rejects_approved_without_confirmation(self):
        record = self.records_doc["records"][self.fixture_id]
        record["decision"] = "approved"
        record["review_status"] = "approved"
        record["reviewer_reference"] = "reviewer-ref-5"
        record["reviewed_at"] = rr.utc_now_iso()
        record["approval_confirmation"] = False
        errors = self._write_and_validate(self.records_doc)
        self.assertTrue(any("explicit human approval" in e for e in errors))

    def test_validator_requires_correction_original_in_history(self):
        record = self.records_doc["records"][self.fixture_id]
        record["corrections"] = [
            {
                "field": "expected_labels",
                "original_expected_labels": list(
                    self.manifest_fixture["expected_labels"]
                ),
                "proposed_expected_labels": ["other"],
                "status": "proposed_pending_approval",
                "recorded_at": rr.utc_now_iso(),
                "reviewer_reference": "reviewer-ref-6",
            }
        ]
        errors = self._write_and_validate(self.records_doc)
        self.assertTrue(
            any("preserved in review history" in error for error in errors)
        )


if __name__ == "__main__":
    unittest.main()
