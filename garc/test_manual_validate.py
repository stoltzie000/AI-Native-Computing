import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from manual_validate import run_manual
from queue_worker import CONTROLLER_BRANCH


class ManualValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        self.root = base / "checkout"
        self.out = base / "out"
        self.queue = self.root / "garc" / "queue.json"
        self.queue.parent.mkdir(parents=True)
        self.revision = "a" * 40
        self.write_queue(True)

    def write_queue(self, paused):
        self.queue.write_text(json.dumps({
            "version": 1, "paused": paused,
            "tasks": [{"branch": CONTROLLER_BRANCH, "task": {
                "id": "persistent", "revision": self.revision,
                "operation": "validate_garc"}}],
        }))

    @patch("manual_validate.validate")
    def test_runs_only_manual_task_and_leaves_persisted_queue_unchanged(self, worker):
        original = self.queue.read_bytes()
        worker.return_value = {"gate": {"status": "accepted"}}
        result = run_manual(self.root, self.revision, "manual", self.out)
        self.assertEqual(result, worker.return_value)
        worker.assert_called_once_with(
            {"id": "manual", "revision": self.revision, "operation": "validate_garc"},
            self.root, CONTROLLER_BRANCH, self.revision,
            self.out / "receipts.jsonl", self.out / "evidence", self.out / "gate.jsonl")
        self.assertEqual(self.queue.read_bytes(), original)

    @patch("manual_validate.validate")
    def test_rejects_unpaused_queue_or_invalid_task(self, worker):
        with self.assertRaisesRegex(ValueError, "invalid or already accepted"):
            run_manual(self.root, self.revision, "../../bad", self.out)
        self.write_queue(False)
        with self.assertRaisesRegex(ValueError, "stay paused"):
            run_manual(self.root, self.revision, "manual", self.out)
        worker.assert_not_called()

    @patch("manual_validate.validate")
    @patch("manual_validate.accepted_tasks")
    def test_rejects_already_accepted_task(self, accepted, worker):
        accepted.return_value = {("manual", self.revision)}
        with self.assertRaisesRegex(ValueError, "already accepted"):
            run_manual(self.root, self.revision, "manual", self.out)
        worker.assert_not_called()
