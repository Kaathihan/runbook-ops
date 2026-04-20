# runbook-ops

**Idempotent Runbook-as-Code Engine for MSP Client Onboarding & Employee Offboarding** with Terraform-style dry-run planning, destructive-action approval gates, SQLite state tracking, and automatic PSA ticket-note generation.

Built with Python 3.11+ standard library only (`json`, `sqlite3`, `dataclasses`, `datetime`, `argparse`) — **zero runtime dependencies**.

## Workflow Architecture

```mermaid
flowchart TD
    A["init-sample / Runbook JSON"] --> B["DAG Validation & Fingerprinting"]
    B --> C{"plan vs state.db"}
    C -->|"Fingerprint Match"| D["= NO-OP (Already Completed)"]
    C -->|"Pending & Safe"| E["+ WILL EXECUTE"]
    C -->|"Pending & Destructive"| F["! REQUIRES APPROVAL"]
    E --> G["apply"]
    F -->|"--auto-approve or y/N"| G
    F -->|"No Approval"| H["Blocked (Exit Code 2)"]
    G --> I["Pluggable Adapters (M365 / RMM / MFA / PSA)"]
    I -->|"Success"| J["Persist Fingerprint in state.db"]
    I -->|"--ticket-md"| K["Generate Timestamped PSA Markdown Note"]
```

## Key Features

- **Idempotent Execution (`state.db`)**: Every step is fingerprinted via SHA-256 (`runbook_id + step_id + adapter + action + params`). Re-running `apply` skips completed steps unless their parameters change.
- **Terraform-Style `plan`**: Inspect exactly what will execute (`+`), what requires approval (`!`), and what is already completed (`=`) before touching any system.
- **Approval Gates**: Risky steps flagged with `"destructive": true` (such as `revoke_sessions`, `convert_mailbox_shared`, `wipe_device`, `revoke_mfa_tokens`) are blocked unless `--auto-approve` is passed or an operator confirms interactively.
- **Dependency-Aware DAG**: Steps declare `depends_on`; the engine topologically orders execution and skips downstream steps if an upstream dependency fails or is blocked.
- **Pluggable Adapters**: Built-in adapters for `m365` (Entra ID / Exchange Online), `rmm`, `mfa`, and `psa`. Operates in safe local simulation mode when live API credentials are absent, and supports `--dry-run` for zero-mutation verification.
- **PSA Ticket-Note Generation**: Exports a timestamped, audit-ready Markdown table (`--ticket-md ticket-note.md`) ready to paste into ConnectWise Manage, Autotask, or HaloPSA.

## Installation

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Quick Start

### 1. Generate a Sample Runbook

```bash
.venv/bin/runbook-ops init-sample --out offboard.json
# Or generate an onboarding runbook:
.venv/bin/runbook-ops init-sample --type onboarding --out onboard.json
```

### 2. Plan (Dry-Run Diff Against `state.db`)

```bash
.venv/bin/runbook-ops plan --runbook offboard.json --state state.db
```

### 3. Apply with Approval Gate & PSA Ticket Note

```bash
# Run safe steps only (destructive steps are gated; returns exit code 2)
.venv/bin/runbook-ops apply --runbook offboard.json --state state.db --non-interactive

# Approve all steps and generate a PSA Markdown note
.venv/bin/runbook-ops apply --runbook offboard.json --state state.db --auto-approve --ticket-md ticket-note.md
```

## Running Tests

```bash
.venv/bin/pytest
```

## License

MIT

## Security

See [SECURITY.md](SECURITY.md) for the threat model, security controls, known limits, and private vulnerability reporting.
