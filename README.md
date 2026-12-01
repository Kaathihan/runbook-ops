# runbook-ops

[![CI](https://github.com/Kaathihan/runbook-ops/actions/workflows/ci.yml/badge.svg)](https://github.com/Kaathihan/runbook-ops/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Kaathihan/runbook-ops/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kaathihan/runbook-ops/actions/workflows/codeql.yml)

**Idempotent Runbook-as-Code Engine for MSP Client Onboarding & Employee Offboarding** with Terraform-style dry-run planning, destructive-action approval gates, SQLite state tracking, and automatic PSA ticket-note generation.

Built with Python 3.11+ standard library only (`json`, `sqlite3`, `dataclasses`, `datetime`, `argparse`) — **zero runtime dependencies**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="runbook-ops terminal preview" src="assets/hero-light.svg" width="880">
</picture>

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

## Field Use Cases

### 1. Idempotent Employee Offboarding with Destructive-Action Gates
- **Scenario:** A technician runs an offboarding runbook that must disable the user, export audit logs, and then perform irreversible actions (`revoke_sessions`, `convert_mailbox_shared`, `revoke_mfa_tokens`) only after explicit approval.
- **Command:** `.venv/bin/runbook-ops plan --runbook offboard.json --state state.db` followed by `.venv/bin/runbook-ops apply --runbook offboard.json --state state.db --auto-approve --ticket-md ticket-note.md`
- **Outcome:** Shows a Terraform-style `+`/`=`/`!` diff against `state.db`, blocks destructive steps without approval (exit code `2` in `--non-interactive` mode), skips already-completed steps on re-runs, and generates a timestamped PSA ticket note.

### 2. Repeatable Client Onboarding Across M365, RMM, and PSA
- **Scenario:** An MSP onboards a new client tenant and wants deterministic, resumable execution if a single step fails mid-runbook.
- **Command:** `.venv/bin/runbook-ops apply --runbook onboard.json --state state.db --ticket-md onboard-note.md`
- **Outcome:** Executes DAG-ordered steps, persists SHA-256 step fingerprints in `state.db` so retries never duplicate completed actions, and exports an audit-ready Markdown table for ConnectWise, Autotask, or HaloPSA.

---

## Runnable Examples

End-to-end runnable scripts and sample output are available in [`examples/`](examples/):

- [`examples/demo.sh`](examples/demo.sh) — Bash demo script (generates an offboarding runbook, previews the plan, and applies it into a temporary directory)
- [`examples/demo.ps1`](examples/demo.ps1) — Windows PowerShell equivalent
- [`examples/sample-ticket-note.md`](examples/sample-ticket-note.md) — Real generated Markdown PSA execution note

```bash
./examples/demo.sh
```

---

## Running Tests

```bash
.venv/bin/pytest
```

## License

MIT

## Security

See [SECURITY.md](SECURITY.md) for the threat model, security controls, known limits, and private vulnerability reporting.
