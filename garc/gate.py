"""Deterministic completion gate; it never executes task or manifest content."""
import hashlib
import json
import re
from pathlib import Path

from ledger import append
from receipts import RECEIPT_KEYS, REPOSITORY, valid_sha

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
READ_ONLY_ACTIONS = {"inspect_state", "validate_garc"}


def _artifact_digest(root, item):
    if not isinstance(item, dict) or set(item) != {"path", "sha256", "size_bytes"}:
        return None
    if (not isinstance(item["path"], str) or not item["path"]
            or not isinstance(item["sha256"], str)
            or SHA256_RE.fullmatch(item["sha256"]) is None
            or type(item["size_bytes"]) is not int or item["size_bytes"] < 0):
        return None
    base = Path(root).resolve()
    candidate = (base / item["path"]).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    content = candidate.read_bytes()
    if (len(content) != item["size_bytes"]
            or hashlib.sha256(content).hexdigest() != item["sha256"]):
        return None
    try:
        evidence = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return evidence if isinstance(evidence, dict) else None


def evaluate(receipt, current_branch, current_head, evidence_root,
             project_state_required=None):
    """Return a stable decision and all rejection reasons for one receipt."""
    reasons = []
    if not isinstance(receipt, dict) or set(receipt) != RECEIPT_KEYS:
        return {"status": "rejected", "reasons": ["invalid_receipt_schema"]}

    if type(receipt["schema_version"]) is not int or receipt["schema_version"] != 1:
        reasons.append("unsupported_schema_version")
    if receipt["repository"] != REPOSITORY:
        reasons.append("repository_mismatch")
    if not isinstance(receipt["task_id"], str) or not receipt["task_id"]:
        reasons.append("missing_task_id")
    if not isinstance(receipt["run_id"], str) or not receipt["run_id"]:
        reasons.append("missing_run_id")
    if receipt["branch"] != current_branch:
        reasons.append("branch_mismatch")
    if not valid_sha(receipt["expected_parent_sha"]):
        reasons.append("invalid_expected_parent_sha")
    if not valid_sha(receipt["resulting_commit_sha"]):
        reasons.append("invalid_resulting_commit_sha")
    elif receipt["resulting_commit_sha"] != current_head:
        reasons.append("branch_head_mismatch")
    if receipt["execution_status"] != "completed":
        reasons.append("execution_not_completed")
    if not isinstance(receipt["engineering_action"], str) or not receipt["engineering_action"]:
        reasons.append("missing_engineering_action")
    elif (receipt["engineering_action"] in READ_ONLY_ACTIONS
          and receipt["expected_parent_sha"] != receipt["resulting_commit_sha"]):
        reasons.append("read_only_revision_changed")
    if not isinstance(receipt["started_at"], str) or not receipt["started_at"]:
        reasons.append("missing_started_at")
    if not isinstance(receipt["completed_at"], str) or not receipt["completed_at"]:
        reasons.append("missing_completed_at")
    if not isinstance(receipt["changed_files"], list) or any(
            not isinstance(item, str) for item in receipt["changed_files"]):
        reasons.append("invalid_changed_files")
    if not isinstance(receipt["ci_run_ids"], list):
        reasons.append("invalid_ci_run_ids")
    if not isinstance(receipt["blockers"], list):
        reasons.append("invalid_blockers")
    elif receipt["blockers"]:
        reasons.append("task_has_blockers")
    if receipt["next_eligible_task"] is not None and not isinstance(receipt["next_eligible_task"], str):
        reasons.append("invalid_next_eligible_task")
    if type(receipt["project_state_updated"]) is not bool:
        reasons.append("invalid_project_state_updated")
    elif project_state_required is None:
        project_state_required = (receipt["engineering_action"] not in READ_ONLY_ACTIONS
                                  or bool(receipt["changed_files"]))
    elif type(project_state_required) is not bool:
        reasons.append("invalid_project_state_requirement")
    if (type(receipt["project_state_updated"]) is bool
            and project_state_required and not receipt["project_state_updated"]):
        reasons.append("project_state_not_persisted")

    results = receipt["validation_results"]
    if not isinstance(results, list) or not results:
        reasons.append("missing_validation_results")
    elif any(not isinstance(result, dict)
             or result.get("status") != "passed"
             or result.get("return_code") != 0
             for result in results):
        reasons.append("validation_failed_or_unverified")

    artifacts = receipt["evidence_artifacts"]
    verified_evidence = []
    if not isinstance(artifacts, list) or not artifacts:
        reasons.append("missing_evidence_artifacts")
        artifact_hashes = set()
    else:
        artifact_hashes = set()
        for artifact in artifacts:
            evidence = _artifact_digest(evidence_root, artifact)
            if evidence is None:
                reasons.append("evidence_artifact_invalid")
            elif isinstance(artifact, dict):
                artifact_hashes.add(artifact["sha256"])
                verified_evidence.append(evidence)

    for evidence in verified_evidence:
        if (evidence.get("schema_version") != 1
                or evidence.get("task_id") != receipt["task_id"]
                or evidence.get("run_id") != receipt["run_id"]
                or evidence.get("repository") != REPOSITORY
                or evidence.get("branch") != receipt["branch"]
                or evidence.get("revision") != receipt["resulting_commit_sha"]
                or evidence.get("validator") != "garc.validation_worker"
                or evidence.get("status") != "passed"
                or evidence.get("return_code") != 0):
            reasons.append("evidence_content_mismatch")

    if isinstance(results, list) and verified_evidence:
        checked = {evidence.get("validation") for evidence in verified_evidence}
        if any(not isinstance(result, dict) or result.get("check") not in checked
               for result in results):
            reasons.append("validation_evidence_mismatch")
        if (not isinstance(results, list) or len(results) != 1
                or not isinstance(results[0], dict)
                or results[0].get("check") != evidence.get("validation")
                or results[0].get("status") != evidence.get("status")
                or results[0].get("return_code") != evidence.get("return_code")):
            reasons.append("validation_receipt_mismatch")

    independent = receipt["independent_verification"]
    if (not isinstance(independent, dict)
            or independent.get("status") != "passed"
            or independent.get("validator") != "garc.validation_worker"
            or not isinstance(independent.get("evidence_sha256"), str)
            or independent.get("evidence_sha256") not in artifact_hashes):
        reasons.append("independent_verification_missing")

    return {"status": "accepted" if not reasons else "rejected",
            "task_id": receipt["task_id"], "run_id": receipt["run_id"],
            "reasons": sorted(set(reasons))}


def append_decision(path, receipt, decision):
    """Persist the gate result; planners can dedupe only accepted runs."""
    if (not isinstance(decision, dict)
            or decision.get("task_id") != receipt.get("task_id")
            or decision.get("run_id") != receipt.get("run_id")
            or decision.get("status") not in {"accepted", "rejected"}):
        raise ValueError("Gate decision does not match receipt")
    append(path, {
        "schema_version": 1,
        "task_id": receipt["task_id"],
        "run_id": receipt["run_id"],
        "branch": receipt["branch"],
        "revision": receipt["resulting_commit_sha"],
        "status": decision["status"],
        "reasons": decision["reasons"],
    })
