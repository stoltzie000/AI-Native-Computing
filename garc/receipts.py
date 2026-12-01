"""Versioned append-only completion receipts for GARC tasks."""
from datetime import datetime, timezone
import re
import uuid

from ledger import append, load

REPOSITORY = "stoltzie000/AI-Native-Computing"
RECEIPT_KEYS = {
    "schema_version", "task_id", "run_id", "repository", "branch",
    "expected_parent_sha", "resulting_commit_sha", "started_at",
    "completed_at", "execution_status", "engineering_action",
    "changed_files", "validation_results", "evidence_artifacts",
    "ci_run_ids", "independent_verification", "project_state_updated",
    "blockers", "next_eligible_task",
}
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def utc_now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def new_receipt(task_id, branch, expected_parent_sha, engineering_action,
                run_id=None, started_at=None):
    """Create an incomplete receipt; a gate must promote no status implicitly."""
    return {
        "schema_version": 1,
        "task_id": task_id,
        "run_id": run_id or uuid.uuid4().hex,
        "repository": REPOSITORY,
        "branch": branch,
        "expected_parent_sha": expected_parent_sha,
        "resulting_commit_sha": expected_parent_sha,
        "started_at": started_at or utc_now(),
        "completed_at": None,
        "execution_status": "interrupted",
        "engineering_action": engineering_action,
        "changed_files": [],
        "validation_results": [],
        "evidence_artifacts": [],
        "ci_run_ids": [],
        "independent_verification": None,
        "project_state_updated": False,
        "blockers": [],
        "next_eligible_task": None,
    }


def append_receipt(path, receipt):
    """Append a receipt without replacing any earlier execution record."""
    if not isinstance(receipt, dict) or set(receipt) != RECEIPT_KEYS:
        raise ValueError("Receipt does not match schema version 1")
    append(path, receipt)


def read_receipts(path):
    return load(path)


def accepted_tasks(receipts, gate_events):
    """Return task/revision keys only when a durable gate event accepts a receipt."""
    accepted_runs = {
        (event.get("task_id"), event.get("run_id"), event.get("branch"), event.get("revision"))
        for event in gate_events
        if isinstance(event, dict) and event.get("status") == "accepted"
    }
    return {
        (receipt.get("task_id"), receipt.get("resulting_commit_sha"))
        for receipt in receipts
        if isinstance(receipt, dict)
        and receipt.get("execution_status") == "completed"
        and (receipt.get("task_id"), receipt.get("run_id"), receipt.get("branch"),
             receipt.get("resulting_commit_sha")) in accepted_runs
        and isinstance(receipt.get("resulting_commit_sha"), str)
        and isinstance(receipt.get("task_id"), str)
    }


def valid_sha(value):
    return isinstance(value, str) and SHA_RE.fullmatch(value) is not None
