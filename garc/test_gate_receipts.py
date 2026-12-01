import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from gate import evaluate
from receipts import REPOSITORY, accepted_tasks, new_receipt


class GateReceiptTests(unittest.TestCase):
    def make_valid(self, root):
        head = "a" * 40
        receipt = new_receipt("garc-check", "research/autonomous-controller",
                              head, "validate_garc", run_id="run-1")
        receipt.update({
            "completed_at": "2026-12-01T12:00:00Z",
            "execution_status": "completed",
            "validation_results": [{"check": "validate_garc", "status": "passed",
                                    "return_code": 0}],
            "project_state_updated": True,
        })
        evidence = {
            "schema_version": 1,
            "task_id": receipt["task_id"],
            "run_id": receipt["run_id"],
            "repository": REPOSITORY,
            "branch": receipt["branch"],
            "revision": head,
            "validator": "garc.validation_worker",
            "validation": "validate_garc",
            "status": "passed",
            "return_code": 0,
        }
        payload = (json.dumps(evidence, sort_keys=True, separators=(",", ":")) + "\n").encode()
        (root / "evidence.json").write_bytes(payload)
        digest = hashlib.sha256(payload).hexdigest()
        receipt["evidence_artifacts"] = [{"path": "evidence.json", "sha256": digest,
                                          "size_bytes": len(payload)}]
        receipt["independent_verification"] = {
            "status": "passed", "validator": "garc.validation_worker",
            "evidence_sha256": digest,
        }
        return receipt, head

    def test_accepts_complete_receipt_and_verified_artifact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt, head = self.make_valid(root)
            decision = evaluate(receipt, receipt["branch"], head, root)
            self.assertEqual(decision["status"], "accepted")
            self.assertEqual(decision["reasons"], [])
            event = dict(decision, branch=receipt["branch"], revision=head)
            self.assertEqual(accepted_tasks([receipt], [event]),
                             {(receipt["task_id"], head)})

    def test_rejects_head_mismatch_and_missing_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt, _ = self.make_valid(root)
            receipt["validation_results"] = []
            decision = evaluate(receipt, receipt["branch"], "b" * 40, root)
            self.assertEqual(decision["status"], "rejected")
            self.assertIn("branch_head_mismatch", decision["reasons"])
            self.assertIn("missing_validation_results", decision["reasons"])

    def test_rejects_pass_label_with_nonzero_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt, head = self.make_valid(root)
            receipt["validation_results"][0]["return_code"] = 1
            decision = evaluate(receipt, receipt["branch"], head, root)
            self.assertEqual(decision["status"], "rejected")
            self.assertIn("validation_failed_or_unverified", decision["reasons"])
            self.assertIn("validation_receipt_mismatch", decision["reasons"])

    def test_rejects_failed_artifact_even_with_positive_receipt_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt, head = self.make_valid(root)
            data = json.loads((root / "evidence.json").read_text())
            data["status"] = "failed"
            payload = (json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n").encode()
            (root / "evidence.json").write_bytes(payload)
            receipt["evidence_artifacts"][0].update({
                "sha256": hashlib.sha256(payload).hexdigest(),
                "size_bytes": len(payload),
            })
            receipt["independent_verification"]["evidence_sha256"] = hashlib.sha256(payload).hexdigest()
            decision = evaluate(receipt, receipt["branch"], head, root)
            self.assertIn("evidence_content_mismatch", decision["reasons"])

    def test_read_only_task_can_omit_project_state_requirement(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            receipt, head = self.make_valid(root)
            receipt["project_state_updated"] = False
            self.assertEqual(evaluate(receipt, receipt["branch"], head, root,
                                      project_state_required=False)["status"], "accepted")
            self.assertEqual(evaluate(receipt, receipt["branch"], head, root)["status"],
                             "accepted")
            receipt["engineering_action"] = "implement"
            self.assertIn("project_state_not_persisted",
                          evaluate(receipt, receipt["branch"], head, root)["reasons"])


if __name__ == "__main__":
    unittest.main()
