# runbook-ops

[![CI](https://github.com/Kaathihan/runbook-ops/actions/workflows/ci.yml/badge.svg)](https://github.com/Kaathihan/runbook-ops/actions/workflows/ci.yml)
[![CodeQL](https://github.com/Kaathihan/runbook-ops/actions/workflows/codeql.yml/badge.svg)](https://github.com/Kaathihan/runbook-ops/actions/workflows/codeql.yml)

Zero-dependency Python 3.11+ idempotent runbook engine for MSP client onboarding and employee offboarding.

Uses SHA-256 step fingerprinting in SQLite (`state.db`), Terraform-style `plan` diffs (`+` execute, `=` no-op, `!` approval required), DAG dependency ordering (`depends_on`), and approval gates for `"destructive": true` steps (`revoke_sessions`, `convert_mailbox_shared`, `wipe_device`, `revoke_mfa_tokens`). Built-in `m365`, `rmm`, `mfa`, and `psa` adapters run in local simulation mode when live credentials are absent, and `--ticket-md` exports a timestamped PSA note.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="runbook-ops terminal preview" src="assets/hero-light.svg" width="880">
</picture>

## Workflow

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

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

## Usage

Generate a sample offboarding or onboarding runbook:

```bash
.venv/bin/runbook-ops init-sample --out offboard.json
.venv/bin/runbook-ops init-sample --type onboarding --out onboard.json
```

Preview the dry-run plan against `state.db`:

```bash
.venv/bin/runbook-ops plan --runbook offboard.json --state state.db
```

Apply safe steps only (destructive steps stay blocked and return exit code `2` in `--non-interactive` mode), or approve all steps and write a PSA ticket note (add `--dry-run` for zero-mutation verification):

```bash
.venv/bin/runbook-ops apply --runbook offboard.json --state state.db --non-interactive
.venv/bin/runbook-ops apply --runbook offboard.json --state state.db --auto-approve --ticket-md ticket-note.md
```

## Examples

- [`examples/demo.sh`](examples/demo.sh) (Bash demo into a temporary directory)
- [`examples/demo.ps1`](examples/demo.ps1) (PowerShell equivalent)
- [`examples/sample-ticket-note.md`](examples/sample-ticket-note.md) (generated PSA execution note)

```bash
./examples/demo.sh
```

## Tests

```bash
.venv/bin/pytest -q
```

11 tests.

## License

MIT

## Security

See [SECURITY.md](SECURITY.md) for the threat model, controls, known limits, and vulnerability reporting.
