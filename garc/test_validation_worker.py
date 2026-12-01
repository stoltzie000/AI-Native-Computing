import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from validation_worker import CONTROLLER_BRANCH, validate


class ValidationWorkerTests(unittest.TestCase):
    def run_worker(self, return_code=0):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        root = base / "checkout"
        root.mkdir()
        receipt_path = base / "state" / "receipts.jsonl"
        gate_path = base / "state" / "gate.jsonl"
        evidence_root = base / "state" / "evidence"
        head = "a" * 40
        task = {"id": "test-garc", "revision": head, "operation": "validate_garc"}
        command_result = subprocess.CompletedProcess(
            args=[], returncode=return_code, stdout="unit test output", stderr="")
        with patch("validation_worker._run_git", side_effect=[
                CONTROLLER_BRANCH, head, "", CONTROLLER_BRANCH, head]), \
             patch("validation_worker.subprocess.run", return_value=command_result) as run:
            outcome = validate(task, root, CONTROLLER_BRANCH, head, receipt_path,
                               evidence_root, gate_path)
        return outcome, receipt_path, evidence_root, gate_path, run

    def test_runs_only_fixed_validator_and_persists_receipt_evidence(self):
        outcome, receipt_path, evidence_root, gate_path, run = self.run_worker()
        receipt = outcome["receipt"]
        self.assertEqual(receipt["execution_status"], "completed")
        self.assertEqual(receipt["independent_verification"]["status"], "passed")
        self.assertEqual(outcome["gate"]["status"], "accepted")
        self.assertTrue(receipt_path.is_file())
        self.assertEqual(len(receipt_path.read_text().splitlines()), 1)
        self.assertEqual(json.loads(gate_path.read_text().splitlines()[0])["status"], "accepted")
        artifact = evidence_root / receipt["evidence_artifacts"][0]["path"]
        evidence = json.loads(artifact.read_text())
        self.assertEqual(evidence["status"], "passed")
        command = run.call_args.args[0]
        self.assertEqual(command[1:], ["-B", "-m", "unittest", "discover", "-s", "garc",
                                      "-p", "test_*.py", "-v"])
        self.assertNotIn("shell", run.call_args.kwargs)

    def test_failure_is_appended_as_retryable_without_passing_receipt(self):
        outcome, receipt_path, _, gate_path, _ = self.run_worker(return_code=2)
        receipt = outcome["receipt"]
        persisted = json.loads(receipt_path.read_text().splitlines()[0])
        self.assertEqual(receipt["execution_status"], "retryable")
        self.assertEqual(outcome["gate"]["status"], "rejected")
        self.assertEqual(persisted["validation_results"][0]["status"], "failed")
        self.assertEqual(persisted["independent_verification"]["status"], "failed")
        self.assertEqual(json.loads(gate_path.read_text().splitlines()[0])["status"], "rejected")

    def test_rejects_arbitrary_operation_and_in_checkout_receipt_path(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "checkout"
            root.mkdir()
            head = "a" * 40
            task = {"id": "x", "revision": head, "operation": "shell"}
            with self.assertRaises(ValueError):
                validate(task, root, CONTROLLER_BRANCH, head, base / "receipts.jsonl",
                         base / "evidence", base / "gate.jsonl")
            task["operation"] = "validate_garc"
            with self.assertRaises(ValueError):
                validate(task, root, CONTROLLER_BRANCH, head,
                         root / "receipts.jsonl", base / "evidence", base / "gate.jsonl")


if __name__ == "__main__":
    unittest.main()
