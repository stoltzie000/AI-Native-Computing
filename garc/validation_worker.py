"""Bounded independent GARC validator; task data cannot supply commands."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

from controller import BRANCHES
from gate import append_decision, evaluate
from ledger import load
from manifest import eligible
from receipts import accepted_tasks, append_receipt, new_receipt, read_receipts, utc_now

CONTROLLER_BRANCH = "research/autonomous-controller"
ALLOWED_VALIDATION = {
    "validate_garc": (sys.executable, "-B", "-m", "unittest", "discover",
                      "-s", "garc", "-p", "test_*.py", "-v"),
}
MAX_TIMEOUT_SECONDS = 300
DEFAULT_TIMEOUT_SECONDS = 120


def _run_git(root, *args):
    return subprocess.run(["git", *args], cwd=str(root), check=True,
                          capture_output=True, text=True, timeout=15).stdout.strip()


def _is_inside(candidate, parent):
    try:
        candidate.relative_to(parent)
        return True
    except ValueError:
        return False


def validate(task, repository_root, branch, expected_head, receipt_path,
             evidence_root, gate_path, timeout_seconds=DEFAULT_TIMEOUT_SECONDS):
    """Run one named validator, append an outcome, and return the receipt.

    Receipt and evidence paths must be outside the checkout. The worker does
    not modify tracked/untracked repository files or create commits.
    """
    root = Path(repository_root).resolve()
    receipt_file = Path(receipt_path).resolve()
    evidence_dir = Path(evidence_root).resolve()
    gate_file = Path(gate_path).resolve()
    if any(_is_inside(path, root) for path in (receipt_file, evidence_dir, gate_file)):
        raise ValueError("Receipt and evidence storage must be outside the checkout")
    if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= MAX_TIMEOUT_SECONDS:
        raise ValueError("Validation timeout outside allowed range")
    if branch != CONTROLLER_BRANCH or branch not in (set(BRANCHES) | {CONTROLLER_BRANCH}):
        raise ValueError("Branch not allowlisted for GARC validation")
    if not eligible(task, expected_head, set()) or task["operation"] not in ALLOWED_VALIDATION:
        raise ValueError("Task is not an allowlisted validation manifest")
    previous_receipts = read_receipts(receipt_file)
    previous_decisions = load(gate_file)
    if (task["id"], expected_head) in accepted_tasks(previous_receipts, previous_decisions):
        raise ValueError("Task and revision already have an accepted receipt")

    actual_branch = _run_git(root, "branch", "--show-current")
    actual_head = _run_git(root, "rev-parse", "HEAD")
    if actual_branch != branch or actual_head != expected_head:
        raise ValueError("Checkout does not match the pinned branch and revision")
    if _run_git(root, "status", "--porcelain"):
        raise ValueError("Validation requires a clean checkout")

    receipt = new_receipt(task["id"], branch, expected_head, task["operation"])
    run_id = receipt["run_id"]
    evidence_dir.mkdir(parents=True, exist_ok=True)
    started = receipt["started_at"]
    command = list(ALLOWED_VALIDATION[task["operation"]])
    timed_out = False
    try:
        result = subprocess.run(command, cwd=str(root), check=False,
                                capture_output=True, text=True,
                                timeout=timeout_seconds)
        return_code = result.returncode
        stdout = result.stdout[-20000:]
        stderr = result.stderr[-20000:]
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        return_code = None
        stdout = _text_tail(exc.stdout)
        stderr = _text_tail(exc.stderr)
    except OSError as exc:
        return_code = None
        stdout = ""
        stderr = f"{type(exc).__name__}: {exc}"

    passed = return_code == 0 and not timed_out
    status = "passed" if passed else ("timed_out" if timed_out else "failed")
    evidence = {
        "schema_version": 1,
        "task_id": task["id"],
        "run_id": run_id,
        "repository": "stoltzie000/AI-Native-Computing",
        "branch": branch,
        "revision": expected_head,
        "validator": "garc.validation_worker",
        "validation": task["operation"],
        "status": status,
        "return_code": return_code,
        "timeout_seconds": timeout_seconds,
        "started_at": started,
        "completed_at": utc_now(),
        "stdout_tail": stdout,
        "stderr_tail": stderr,
    }
    payload = (json.dumps(evidence, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    filename = f"{task['id']}-{run_id}.json"
    artifact = evidence_dir / filename
    artifact.write_bytes(payload)
    artifact_hash = hashlib.sha256(payload).hexdigest()

    receipt.update({
        "completed_at": evidence["completed_at"],
        "execution_status": "completed" if passed else ("retryable" if timed_out or return_code is not None else "blocked"),
        "validation_results": [{"check": task["operation"], "status": status,
                                "return_code": return_code}],
        "evidence_artifacts": [{"path": filename, "sha256": artifact_hash,
                                 "size_bytes": len(payload)}],
        "independent_verification": {
            "status": "passed" if passed else "failed",
            "validator": "garc.validation_worker",
            "evidence_sha256": artifact_hash,
        },
        "blockers": [] if passed else [
            "validation_timeout" if timed_out else f"validation_exit_{return_code}"
        ],
    })

    # Re-read the checkout identity after validation, so a concurrent ref
    # movement cannot be reported as a valid pinned run.
    try:
        end_branch = _run_git(root, "branch", "--show-current")
        end_head = _run_git(root, "rev-parse", "HEAD")
    except (OSError, subprocess.SubprocessError):
        end_branch, end_head = None, None
    if end_branch != branch or end_head != expected_head:
        receipt["execution_status"] = "blocked"
        receipt["blockers"].append("checkout_changed_during_validation")

    receipt_file.parent.mkdir(parents=True, exist_ok=True)
    append_receipt(receipt_file, receipt)
    gate_file.parent.mkdir(parents=True, exist_ok=True)
    persisted = next(record for record in reversed(read_receipts(receipt_file))
                     if record.get("run_id") == run_id)
    decision = evaluate(persisted, branch, end_head, evidence_dir)
    append_decision(gate_file, persisted, decision)
    return {"receipt": persisted, "gate": decision}


def _text_tail(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    return str(value)[-20000:]
