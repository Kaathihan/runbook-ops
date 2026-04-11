"""Reporting utilities for Terraform-style plans and PSA Markdown ticket notes."""

from __future__ import annotations

import json
from typing import Any

from runbook_ops.models import ApplyResult, PlanStatus, RunbookPlan, StepOutcome


_PLAN_SYMBOLS = {
    PlanStatus.WILL_EXECUTE: "+",
    PlanStatus.REQUIRES_APPROVAL: "!",
    PlanStatus.NOOP_COMPLETED: "=",
}

_OUTCOME_LABELS = {
    StepOutcome.SUCCESS: "SUCCESS",
    StepOutcome.SKIPPED_IDEMPOTENT: "SKIPPED (IDEMPOTENT)",
    StepOutcome.SKIPPED_UNAPPROVED: "BLOCKED (APPROVAL)",
    StepOutcome.SKIPPED_DEPENDENCY: "SKIPPED (DEPENDENCY)",
    StepOutcome.DRY_RUN: "DRY-RUN",
    StepOutcome.FAILED: "FAILED",
}


def format_plan_text(plan: RunbookPlan) -> str:
    """Format a RunbookPlan as Terraform-style human-readable output."""
    rb = plan.runbook
    lines: list[str] = [
        f"Runbook: {rb.name} ({rb.id})",
        f"Client:  {rb.client} | Target: {rb.target_user} | Ticket: {rb.ticket_id}",
        "",
        "Planned Steps:",
    ]

    for item in plan.items:
        symbol = _PLAN_SYMBOLS[item.status]
        tag = " [DESTRUCTIVE - APPROVAL REQUIRED]" if item.status == PlanStatus.REQUIRES_APPROVAL else ""
        if item.status == PlanStatus.NOOP_COMPLETED:
            tag = " [NO-OP]"
        lines.append(
            f"  {symbol} {item.step.id} ({item.step.adapter}.{item.step.action}){tag}"
        )
        lines.append(f"      {item.step.name} -- {item.reason}")

    lines.extend(
        [
            "",
            (
                f"Plan: {plan.to_execute_count} to execute, "
                f"{plan.approval_required_count} requiring approval, "
                f"{plan.completed_count} already completed (no-op)."
            ),
        ]
    )
    return "\n".join(lines)


def format_plan_json(plan: RunbookPlan) -> str:
    """Serialize a RunbookPlan to formatted JSON."""
    payload: dict[str, Any] = {
        "runbook_id": plan.runbook.id,
        "name": plan.runbook.name,
        "workflow_type": plan.runbook.workflow_type,
        "client": plan.runbook.client,
        "target_user": plan.runbook.target_user,
        "ticket_id": plan.runbook.ticket_id,
        "summary": {
            "to_execute": plan.to_execute_count,
            "requiring_approval": plan.approval_required_count,
            "completed_noop": plan.completed_count,
        },
        "items": [
            {
                "step_id": item.step.id,
                "name": item.step.name,
                "adapter": item.step.adapter,
                "action": item.step.action,
                "destructive": item.step.destructive,
                "status": item.status.value,
                "fingerprint": item.fingerprint,
                "reason": item.reason,
                "previous_run_at": item.previous_run_at,
            }
            for item in plan.items
        ],
    }
    return json.dumps(payload, indent=2)


def format_apply_text(apply_result: ApplyResult) -> str:
    """Format an ApplyResult for terminal display."""
    rb = apply_result.runbook
    mode = "DRY-RUN" if apply_result.dry_run else "APPLY"
    lines: list[str] = [
        f"Runbook {mode}: {rb.name} ({rb.id})",
        f"Client: {rb.client} | Target: {rb.target_user} | Ticket: {rb.ticket_id}",
        "",
    ]

    for res in apply_result.results:
        label = _OUTCOME_LABELS[res.outcome]
        lines.append(f"  [{label}] {res.step_id} ({res.adapter}.{res.action})")
        lines.append(f"      {res.message}")

    counts = _count_outcomes(apply_result)
    lines.extend(
        [
            "",
            (
                f"Apply Complete ({mode}): "
                f"{counts['executed']} executed, "
                f"{counts['skipped_idempotent']} idempotent skips, "
                f"{counts['blocked']} blocked/skipped, "
                f"{counts['failed']} failed."
            ),
        ]
    )
    return "\n".join(lines)


def generate_ticket_markdown(apply_result: ApplyResult) -> str:
    """Generate a timestamped PSA ticket note in Markdown."""
    rb = apply_result.runbook
    counts = _count_outcomes(apply_result)
    mode = "DRY-RUN" if apply_result.dry_run else "APPLY"

    if apply_result.failed:
        overall_status = "FAILED (Action Required)"
    elif apply_result.approval_blocked:
        overall_status = "PARTIAL (Pending Destructive Approval)"
    elif apply_result.dry_run:
        overall_status = "DRY-RUN COMPLETE"
    else:
        overall_status = "COMPLETED"

    lines: list[str] = [
        f"## PSA Runbook Execution Note: {rb.ticket_id}",
        "",
        f"- **Runbook:** `{rb.id}` ({rb.name})",
        f"- **Workflow:** `{rb.workflow_type}`",
        f"- **Client:** {rb.client}",
        f"- **Target User:** `{rb.target_user}`",
        f"- **Mode:** `{mode}`",
        f"- **Overall Status:** **{overall_status}**",
        f"- **Started (UTC):** `{apply_result.started_at}`",
        f"- **Finished (UTC):** `{apply_result.finished_at}`",
        "",
        "### Summary",
        "",
        f"- Executed: **{counts['executed']}**",
        f"- Idempotent Skips: **{counts['skipped_idempotent']}**",
        f"- Blocked / Dependency Skipped: **{counts['blocked']}**",
        f"- Failed: **{counts['failed']}**",
        "",
        "### Step Execution Log",
        "",
        "| Step ID | Adapter | Action | Destructive | Outcome | Timestamp (UTC) | Details |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]

    for res in apply_result.results:
        dest_str = "Yes" if res.destructive else "No"
        safe_msg = res.message.replace("|", "\\|")
        lines.append(
            f"| `{res.step_id}` | `{res.adapter}` | `{res.action}` | "
            f"{dest_str} | **{_OUTCOME_LABELS[res.outcome]}** | `{res.finished_at}` | {safe_msg} |"
        )

    lines.append("")
    return "\n".join(lines)


def _count_outcomes(apply_result: ApplyResult) -> dict[str, int]:
    executed = sum(
        1
        for r in apply_result.results
        if r.outcome in (StepOutcome.SUCCESS, StepOutcome.DRY_RUN)
    )
    skipped_idempotent = sum(
        1 for r in apply_result.results if r.outcome == StepOutcome.SKIPPED_IDEMPOTENT
    )
    blocked = sum(
        1
        for r in apply_result.results
        if r.outcome in (StepOutcome.SKIPPED_UNAPPROVED, StepOutcome.SKIPPED_DEPENDENCY)
    )
    failed = sum(1 for r in apply_result.results if r.outcome == StepOutcome.FAILED)
    return {
        "executed": executed,
        "skipped_idempotent": skipped_idempotent,
        "blocked": blocked,
        "failed": failed,
    }
