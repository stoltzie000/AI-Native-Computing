"""Run exactly one explicit, read-only GARC validation on the controller branch."""
import argparse
import json
import subprocess
from pathlib import Path

from ledger import load
from queue_worker import CONTROLLER_BRANCH, plan
from receipts import accepted_tasks, read_receipts
from validation_worker import validate


def run_manual(repository, revision, task_id, output):
    root = Path(repository).resolve()
    out = Path(output).resolve()
    tracked_queue = json.loads((root / "garc" / "queue.json").read_text())
    # Validate the persisted queue, but neither resume it nor run its entries.
    plan(tracked_queue, {}, set())
    if tracked_queue["paused"] is not True:
        raise ValueError("Manual validation requires the recurring queue to stay paused")

    receipts = out / "receipts.jsonl"
    decisions = out / "gate.jsonl"
    evidence = out / "evidence"
    completed = accepted_tasks(read_receipts(receipts), load(decisions))
    task = {"id": task_id, "operation": "validate_garc", "revision": revision}
    entry = {"branch": CONTROLLER_BRANCH, "task": task}
    one_shot = {"version": 1, "paused": False, "tasks": [entry]}
    selected = plan(one_shot, {CONTROLLER_BRANCH: revision}, completed)
    if selected != [entry]:
        raise ValueError("Manual task is invalid or already accepted for this revision")
    return validate(selected[0]["task"], root, CONTROLLER_BRANCH, revision,
                    receipts, evidence, decisions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", required=True, help="Full SHA of checked-out controller branch")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--output", type=Path, required=True, help="Evidence storage outside the checkout")
    args = parser.parse_args()
    try:
        result = run_manual(Path(__file__).resolve().parents[1], args.revision,
                            args.task_id, args.output)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"GARC validation blocked: {exc}\n")
    print(json.dumps(result, sort_keys=True), flush=True)
    return 0 if result["gate"]["status"] == "accepted" else 1


if __name__ == "__main__":
    raise SystemExit(main())
