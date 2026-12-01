## PSA Runbook Execution Note: PSA-1042

- **Runbook:** `offboard-jdoe-psa-1042` (MSP Employee Offboarding - jdoe@acme.example)
- **Workflow:** `offboarding`
- **Client:** Acme Corp
- **Target User:** `jdoe@acme.example`
- **Mode:** `APPLY`
- **Overall Status:** **COMPLETED**
- **Started (UTC):** `2026-12-01T19:44:39Z`
- **Finished (UTC):** `2026-12-01T19:44:39Z`

### Summary

- Executed: **10**
- Idempotent Skips: **0**
- Blocked / Dependency Skipped: **0**
- Failed: **0**

### Step Execution Log

| Step ID | Adapter | Action | Destructive | Outcome | Timestamp (UTC) | Details |
| --- | --- | --- | --- | --- | --- | --- |
| `psa-ack-ticket` | `psa` | `update_ticket_status` | No | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:PSA] Completed 'update PSA ticket status' on ticket PSA-1042 |
| `entra-disable-user` | `m365` | `disable_user` | No | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:M365] Completed 'block Entra ID sign-in' for jdoe@acme.example |
| `entra-revoke-sessions` | `m365` | `revoke_sessions` | Yes | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:M365] Completed 'revoke all Entra ID refresh tokens' for jdoe@acme.example |
| `mfa-revoke-tokens` | `mfa` | `revoke_mfa_tokens` | Yes | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:MFA] Completed 'revoke registered MFA tokens and sessions' for jdoe@acme.example (EntraMFA) |
| `rmm-lock-device` | `rmm` | `lock_device` | No | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:RMM] Completed 'lock managed workstation' on WS-JDOE-01 |
| `m365-set-oof` | `m365` | `set_oof_reply` | No | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:M365] Completed 'configure Exchange Online Out-of-Office auto-reply' for jdoe@acme.example |
| `rmm-wipe-device` | `rmm` | `wipe_device` | Yes | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:RMM] Completed 'initiate remote device wipe' on WS-JDOE-01 |
| `m365-convert-shared` | `m365` | `convert_mailbox_shared` | Yes | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:M365] Completed 'convert mailbox to Shared Mailbox' for jdoe@acme.example |
| `m365-remove-licenses` | `m365` | `remove_licenses` | No | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:M365] Completed 'remove assigned M365 licenses' for jdoe@acme.example |
| `psa-stop-billing` | `psa` | `stop_recurring_billing` | No | **SUCCESS** | `2026-12-01T19:44:39Z` | [SIMULATED:PSA] Completed 'remove user seat from PSA recurring billing' on ticket PSA-1042 |
