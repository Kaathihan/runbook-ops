#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
CLI="${REPO_DIR}/.venv/bin/runbook-ops"
if [[ ! -x "$CLI" ]]; then
  CLI="runbook-ops"
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

echo "Running runbook-ops demo in ${WORK_DIR}..."
"$CLI" init-sample \
  --out "${WORK_DIR}/offboard.json" \
  --type offboarding \
  --client "Acme Corp" \
  --user "jdoe@acme.example" \
  --ticket "PSA-1042"

"$CLI" plan --runbook "${WORK_DIR}/offboard.json" --state "${WORK_DIR}/state.db"
"$CLI" apply --runbook "${WORK_DIR}/offboard.json" --state "${WORK_DIR}/state.db" --auto-approve --ticket-md "${WORK_DIR}/ticket-note.md"

echo ""
echo "Generated files in ${WORK_DIR}:"
ls -lh "${WORK_DIR}"
