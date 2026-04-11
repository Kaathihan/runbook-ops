"""Idempotent runbook execution engine and SQLite state store."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Callable
import uuid

from runbook_ops.adapters import AdapterError, AdapterRegistry, ExecutionContext
from runbook_ops.models import (
    ApplyResult,
    PlanItem,
    PlanStatus,
    Runbook,
    RunbookPlan,
    Step,
    StepOutcome,
    StepResult,
)


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class StoredStepState:
    """Persisted execution record for a runbook step."""

    runbook_id: str
    step_id: str
    fingerprint: str
    status: str
    message: str
    executed_at: str


class StateStore:
    """SQLite-backed state store for idempotent runbook tracking."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS step_executions (
                        runbook_id TEXT NOT NULL,
                        step_id TEXT NOT NULL,
                        fingerprint TEXT NOT NULL,
                        status TEXT NOT NULL,
                        adapter TEXT NOT NULL,
                        action TEXT NOT NULL,
                        message TEXT NOT NULL,
                        details_json TEXT NOT NULL,
                        executed_at TEXT NOT NULL,
                        PRIMARY KEY (runbook_id, step_id)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS runbook_runs (
                        run_id TEXT PRIMARY KEY,
                        runbook_id TEXT NOT NULL,
                        ticket_id TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        started_at TEXT NOT NULL,
                        finished_at TEXT NOT NULL,
                        summary_json TEXT NOT NULL
                    )
                    """
                )
        finally:
            conn.close()

    def get_step_state(self, runbook_id: str, step_id: str) -> StoredStepState | None:
        """Fetch the persisted state for a given runbook step, if any."""
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT runbook_id, step_id, fingerprint, status, message, executed_at
                FROM step_executions
                WHERE runbook_id = ? AND step_id = ?
                """,
                (runbook_id, step_id),
            ).fetchone()
            if row is None:
                return None
            return StoredStepState(
                runbook_id=row["runbook_id"],
                step_id=row["step_id"],
                fingerprint=row["fingerprint"],
                status=row["status"],
                message=row["message"],
                executed_at=row["executed_at"],
            )
        finally:
            conn.close()

    def record_step_result(self, runbook_id: str, result: StepResult) -> None:
        """Persist a step execution outcome to SQLite."""
        status = "completed" if result.outcome == StepOutcome.SUCCESS else "failed"
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO step_executions (
                        runbook_id, step_id, fingerprint, status,
                        adapter, action, message, details_json, executed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(runbook_id, step_id) DO UPDATE SET
                        fingerprint = excluded.fingerprint,
                        status = excluded.status,
                        adapter = excluded.adapter,
                        action = excluded.action,
                        message = excluded.message,
                        details_json = excluded.details_json,
                        executed_at = excluded.executed_at
                    """,
                    (
                        runbook_id,
                        result.step_id,
                        result.fingerprint,
                        status,
                        result.adapter,
                        result.action,
                        result.message,
                        json.dumps(result.details, sort_keys=True),
                        result.finished_at,
                    ),
                )
        finally:
            conn.close()

    def record_run(self, apply_result: ApplyResult) -> None:
        """Record an audit log entry for a runbook apply or dry-run invocation."""
        summary = {
            "dry_run": apply_result.dry_run,
            "approval_blocked": apply_result.approval_blocked,
            "failed": apply_result.failed,
            "outcomes": {
                r.step_id: r.outcome.value for r in apply_result.results
            },
        }
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    INSERT INTO runbook_runs (
                        run_id, runbook_id, ticket_id, mode,
                        started_at, finished_at, summary_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        apply_result.runbook.id,
                        apply_result.runbook.ticket_id,
                        "dry-run" if apply_result.dry_run else "apply",
                        apply_result.started_at,
                        apply_result.finished_at,
                        json.dumps(summary, sort_keys=True),
                    ),
                )
        finally:
            conn.close()


class RunbookEngine:
    """Plans and executes idempotent MSP runbooks with approval gates."""

    def __init__(
        self,
        state_store: StateStore,
        registry: AdapterRegistry | None = None,
    ) -> None:
        self.state_store = state_store
        self.registry = registry or AdapterRegistry()

    def plan(self, runbook: Runbook) -> RunbookPlan:
        """Generate a Terraform-style dry-run plan against current state.db."""
        ordered_steps = runbook.validate(valid_adapters=self.registry.adapter_names)
        items: list[PlanItem] = []

        for step in ordered_steps:
            fp = step.fingerprint(runbook.id)
            stored = self.state_store.get_step_state(runbook.id, step.id)

            if stored is not None and stored.status == "completed" and stored.fingerprint == fp:
                items.append(
                    PlanItem(
                        step=step,
                        status=PlanStatus.NOOP_COMPLETED,
                        fingerprint=fp,
                        reason=f"Already completed idempotently at {stored.executed_at}",
                        previous_run_at=stored.executed_at,
                    )
                )
                continue

            if stored is not None and stored.status == "completed" and stored.fingerprint != fp:
                reason = "Step parameters changed since last run"
            elif stored is not None and stored.status == "failed":
                reason = f"Previous execution failed at {stored.executed_at}; will retry"
            else:
                reason = "Not yet executed in state store"

            status = (
                PlanStatus.REQUIRES_APPROVAL if step.destructive else PlanStatus.WILL_EXECUTE
            )
            items.append(
                PlanItem(
                    step=step,
                    status=status,
                    fingerprint=fp,
                    reason=reason,
                    previous_run_at=stored.executed_at if stored else None,
                )
            )

        return RunbookPlan(runbook=runbook, items=items)

    def apply(
        self,
        runbook: Runbook,
        auto_approve: bool = False,
        dry_run: bool = False,
        approval_callback: Callable[[Step], bool] | None = None,
    ) -> ApplyResult:
        """Execute a runbook plan, enforcing idempotency and destructive approval gates."""
        started_at = utc_now_iso()
        plan = self.plan(runbook)
        context = ExecutionContext(
            client=runbook.client,
            target_user=runbook.target_user,
            ticket_id=runbook.ticket_id,
            dry_run=dry_run,
        )

        results: list[StepResult] = []
        blocked_steps: set[str] = set()
        failed_steps: set[str] = set()
        approval_blocked = False
        has_failure = False

        for item in plan.items:
            step = item.step
            step_start = utc_now_iso()

            if item.status == PlanStatus.NOOP_COMPLETED:
                results.append(
                    StepResult(
                        step_id=step.id,
                        step_name=step.name,
                        adapter=step.adapter,
                        action=step.action,
                        destructive=step.destructive,
                        outcome=StepOutcome.SKIPPED_IDEMPOTENT,
                        message=f"Idempotent skip (completed at {item.previous_run_at})",
                        details={"fingerprint": item.fingerprint},
                        started_at=step_start,
                        finished_at=utc_now_iso(),
                        fingerprint=item.fingerprint,
                    )
                )
                continue

            # Check upstream dependencies
            unmet_failed = [d for d in step.depends_on if d in failed_steps]
            unmet_blocked = [d for d in step.depends_on if d in blocked_steps]
            if unmet_failed or unmet_blocked:
                blocked_steps.add(step.id)
                dep_list = ", ".join(unmet_failed + unmet_blocked)
                results.append(
                    StepResult(
                        step_id=step.id,
                        step_name=step.name,
                        adapter=step.adapter,
                        action=step.action,
                        destructive=step.destructive,
                        outcome=StepOutcome.SKIPPED_DEPENDENCY,
                        message=f"Skipped because upstream dependency did not complete: {dep_list}",
                        details={"blocked_by": unmet_failed + unmet_blocked},
                        started_at=step_start,
                        finished_at=utc_now_iso(),
                        fingerprint=item.fingerprint,
                    )
                )
                continue

            # Enforce approval gate on destructive steps
            if step.destructive and not auto_approve and not dry_run:
                approved = approval_callback(step) if approval_callback is not None else False
                if not approved:
                    approval_blocked = True
                    blocked_steps.add(step.id)
                    results.append(
                        StepResult(
                            step_id=step.id,
                            step_name=step.name,
                            adapter=step.adapter,
                            action=step.action,
                            destructive=step.destructive,
                            outcome=StepOutcome.SKIPPED_UNAPPROVED,
                            message="Blocked by approval gate (destructive step; pass --auto-approve to execute)",
                            details={"approval_required": True},
                            started_at=step_start,
                            finished_at=utc_now_iso(),
                            fingerprint=item.fingerprint,
                        )
                    )
                    continue

            # Execute via adapter
            try:
                adapter = self.registry.get(step.adapter)
                response = adapter.execute(step.action, step.params, context)
                if dry_run:
                    outcome = StepOutcome.DRY_RUN
                elif response.ok:
                    outcome = StepOutcome.SUCCESS
                else:
                    outcome = StepOutcome.FAILED
                message = response.message
                details = response.details
            except AdapterError as exc:
                outcome = StepOutcome.FAILED
                message = str(exc)
                details = {"error": str(exc)}

            step_result = StepResult(
                step_id=step.id,
                step_name=step.name,
                adapter=step.adapter,
                action=step.action,
                destructive=step.destructive,
                outcome=outcome,
                message=message,
                details=details,
                started_at=step_start,
                finished_at=utc_now_iso(),
                fingerprint=item.fingerprint,
            )
            results.append(step_result)

            if outcome == StepOutcome.FAILED:
                has_failure = True
                failed_steps.add(step.id)
                if not dry_run:
                    self.state_store.record_step_result(runbook.id, step_result)
            elif outcome == StepOutcome.SUCCESS and not dry_run:
                self.state_store.record_step_result(runbook.id, step_result)

        apply_result = ApplyResult(
            runbook=runbook,
            plan=plan,
            results=results,
            dry_run=dry_run,
            approval_blocked=approval_blocked,
            failed=has_failure,
            started_at=started_at,
            finished_at=utc_now_iso(),
        )
        if not dry_run:
            self.state_store.record_run(apply_result)
        return apply_result
