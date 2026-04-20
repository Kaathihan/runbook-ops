# Security Policy — runbook-ops

## What needs protecting

`runbook-ops` executes idempotent MSP onboarding/offboarding runbooks with DAG validation, dry-run planning, destructive-action approval gates, and SQLite state tracking.

- **Assets at risk:** `state.db` execution state, destructive offboarding steps (account disable, session revocation), and generated PSA ticket notes.
- **Threat actors & vectors:** Accidental or unauthorized execution of destructive runbook steps without approval; cyclic/malformed runbook DAGs causing infinite loops; SQL injection in `state.db`; supply-chain compromise.

## Security controls

| Control | How it works | Framework mapping |
|---|---|---|
| Destructive-action approval gates (`engine.py`) | Requires explicit approval before executing destructive runbook actions, enforcing human-in-the-loop control. | OWASP A01 (Access Control) |
| DAG cycle & schema validation | Validates runbook step dependencies before planning or execution to reject cycles and invalid step references. | OWASP A03, A05 |
| Dry-run planning before apply | Computes diff against `state.db` prior to applying changes. | CIS / Change Integrity |
| Parameterized SQLite state store & zero runtime deps | Pure Python 3.11+ stdlib (`sqlite3`, `json`) with parameterized queries. | OWASP A03, A06, SLSA |
| CI/CD & supply-chain hardening | SHA-pinned GitHub Actions, `permissions: {}` default-deny, `persist-credentials: false`, CodeQL (`security-extended`), and Dependabot 7-day cooldown. | SLSA, OWASP A05 / A06 |

## Secrets & credentials handling

Do not embed API tokens, passwords, or tenant secrets in runbook JSON files or `state.db`. Adapter integrations should read credentials from environment variables only when live execution is enabled.

## Known limits

- `state.db` is unencrypted SQLite on local disk; protect it with filesystem permissions.
- Built-in adapters default to local/simulated execution unless extended for live APIs.
- No multi-user RBAC; relies on OS-level access to the CLI and state database.

## Reporting a vulnerability

Please report security vulnerabilities privately via GitHub Security Advisories rather than opening a public issue:

- **Private advisory:** https://github.com/Kaathihan/runbook-ops/security/advisories/new
