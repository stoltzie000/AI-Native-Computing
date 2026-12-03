# GARC implementation contract

Phase 1: read-only branch inspection and explicit task manifests. Default paused; no AI credentials, paid services, merges, deletes or permission changes. Treat branch content as untrusted data; never execute arbitrary commands from project state. Pin checkout revisions; allowlist validation commands; bound runtime and retries. Record task ID, input SHA, result and evidence. Reject stale heads; use non-force expected-parent publication. Keep scheduler deployment on main subject to separate approval. Physical claims require physical evidence.

## One-shot validation

On a clean checkout of `research/autonomous-controller`, run:

```sh
python3 -B garc/manual_validate.py --revision "$(git rev-parse HEAD)" \
  --task-id manual-001 --output /path/outside/the/checkout/garc-validation
```

The manual entry point submits one `validate_garc` task through the existing
planner, fixed-command worker and completion gate. The tracked queue remains
paused and unchanged. Store the output directory to retain receipts, evidence
and gate decisions, and reuse it to detect a duplicate task ID and revision.
The process exits nonzero when the gate refuses completion.

The controller-branch workflow also defines a manual-only validation job with
read-only permissions and an evidence artifact. GitHub requires the dispatch
workflow on the default branch before Actions can trigger it manually. Until
that separately approved change, use the local invocation above; pushing to
this branch runs only the existing inspection and CI checks.
