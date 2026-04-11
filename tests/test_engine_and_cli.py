"""Integration tests for RunbookEngine, StateStore, adapters, reporting, and CLI."""

import json
from pathlib import Path

from runbook_ops.adapters import AdapterRegistry, AdapterResponse, BaseAdapter, ExecutionContext
from runbook_ops.cli import main as cli_main
from runbook_ops.engine import RunbookEngine, StateStore
from runbook_ops.models import (
    PlanStatus,
    Runbook,
    Step,
    StepOutcome,
    build_sample_offboarding_runbook,
)
from runbook_ops.report import format_plan_text, generate_ticket_markdown


def test_dry_run_does_not_persist_state(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    store = StateStore(db_path)
    engine = RunbookEngine(store)
    rb = build_sample_offboarding_runbook()

    res = engine.apply(rb, dry_run=True)
    assert res.dry_run is True
    assert not res.approval_blocked
    assert all(r.outcome == StepOutcome.DRY_RUN for r in res.results)

    # Plan after dry-run must still show all steps as unexecuted
    plan = engine.plan(rb)
    assert plan.completed_count == 0
    assert plan.approval_required_count == 4
    assert plan.to_execute_count == len(rb.steps) - 4


def test_approval_gate_and_idempotent_reapply(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    store = StateStore(db_path)
    engine = RunbookEngine(store)
    rb = build_sample_offboarding_runbook()

    # 1. Apply without auto-approve: non-destructive roots run, destructive steps block
    partial = engine.apply(rb, auto_approve=False)
    assert partial.approval_blocked is True
    assert partial.failed is False

    outcomes = {r.step_id: r.outcome for r in partial.results}
    assert outcomes["psa-ack-ticket"] == StepOutcome.SUCCESS
    assert outcomes["entra-disable-user"] == StepOutcome.SUCCESS
    assert outcomes["rmm-lock-device"] == StepOutcome.SUCCESS
    assert outcomes["entra-revoke-sessions"] == StepOutcome.SKIPPED_UNAPPROVED
    assert outcomes["mfa-revoke-tokens"] == StepOutcome.SKIPPED_UNAPPROVED
    assert outcomes["rmm-wipe-device"] == StepOutcome.SKIPPED_UNAPPROVED
    # Downstream of blocked destructive step should be dependency-skipped
    assert outcomes["m365-set-oof"] == StepOutcome.SKIPPED_DEPENDENCY
    assert outcomes["psa-stop-billing"] == StepOutcome.SKIPPED_DEPENDENCY

    # 2. Plan should reflect 3 completed no-ops
    plan2 = engine.plan(rb)
    assert plan2.completed_count == 3
    assert plan2.approval_required_count == 4
    assert plan2.to_execute_count == len(rb.steps) - 7
    assert "Plan: 3 to execute, 4 requiring approval, 3 already completed (no-op)." in format_plan_text(plan2)

    # 3. Apply with --auto-approve: skips the 3 completed, executes remaining 7
    full = engine.apply(rb, auto_approve=True)
    assert full.approval_blocked is False
    assert full.failed is False
    full_outcomes = {r.step_id: r.outcome for r in full.results}
    assert full_outcomes["psa-ack-ticket"] == StepOutcome.SKIPPED_IDEMPOTENT
    assert full_outcomes["entra-disable-user"] == StepOutcome.SKIPPED_IDEMPOTENT
    assert full_outcomes["rmm-lock-device"] == StepOutcome.SKIPPED_IDEMPOTENT
    assert full_outcomes["entra-revoke-sessions"] == StepOutcome.SUCCESS
    assert full_outcomes["m365-convert-shared"] == StepOutcome.SUCCESS
    assert full_outcomes["rmm-wipe-device"] == StepOutcome.SUCCESS
    assert full_outcomes["psa-stop-billing"] == StepOutcome.SUCCESS

    # 4. Second full apply: 100% idempotent no-op
    noop = engine.apply(rb, auto_approve=True)
    assert all(r.outcome == StepOutcome.SKIPPED_IDEMPOTENT for r in noop.results)


def test_changed_step_params_triggers_reexecution(tmp_path: Path) -> None:
    db_path = tmp_path / "state.db"
    store = StateStore(db_path)
    engine = RunbookEngine(store)

    rb1 = Runbook(
        id="rb-param-change",
        name="Param Change",
        workflow_type="offboarding",
        client="Acme",
        target_user="u@acme.com",
        ticket_id="PSA-2",
        steps=[
            Step(
                id="oof",
                name="Set OOF",
                adapter="m365",
                action="set_oof_reply",
                params={"reply_message": "v1"},
            )
        ],
    )
    engine.apply(rb1, auto_approve=True)
    assert engine.plan(rb1).items[0].status == PlanStatus.NOOP_COMPLETED

    rb2 = Runbook(
        id="rb-param-change",
        name="Param Change",
        workflow_type="offboarding",
        client="Acme",
        target_user="u@acme.com",
        ticket_id="PSA-2",
        steps=[
            Step(
                id="oof",
                name="Set OOF",
                adapter="m365",
                action="set_oof_reply",
                params={"reply_message": "v2"},
            )
        ],
    )
    plan2 = engine.plan(rb2)
    assert plan2.items[0].status == PlanStatus.WILL_EXECUTE
    assert "changed" in plan2.items[0].reason.lower()


def test_adapter_failure_blocks_dependents_and_allows_retry(tmp_path: Path) -> None:
    class FlakyAdapter(BaseAdapter):
        name = "m365"
        supported_actions = {"disable_user": "disable user", "remove_licenses": "remove licenses"}

        def __init__(self) -> None:
            self.fail_first = True

        def _execute_simulated(
            self,
            action: str,
            params: dict,
            context: ExecutionContext,
            summary_verb: str,
        ) -> AdapterResponse:
            if action == "disable_user" and self.fail_first:
                self.fail_first = False
                return AdapterResponse(ok=False, message="Simulated Graph API 503")
            return AdapterResponse(ok=True, message=f"OK: {action}")

    registry = AdapterRegistry(adapters=[FlakyAdapter()])
    store = StateStore(tmp_path / "state.db")
    engine = RunbookEngine(store, registry=registry)
    rb = Runbook(
        id="rb-fail",
        name="Fail Test",
        workflow_type="offboarding",
        client="Acme",
        target_user="u@acme.com",
        ticket_id="PSA-3",
        steps=[
            Step(id="s1", name="Disable", adapter="m365", action="disable_user"),
            Step(
                id="s2",
                name="Remove Licenses",
                adapter="m365",
                action="remove_licenses",
                depends_on=["s1"],
            ),
        ],
    )

    res1 = engine.apply(rb, auto_approve=True)
    assert res1.failed is True
    assert res1.results[0].outcome == StepOutcome.FAILED
    assert res1.results[1].outcome == StepOutcome.SKIPPED_DEPENDENCY

    # Retry should succeed
    res2 = engine.apply(rb, auto_approve=True)
    assert res2.failed is False
    assert [r.outcome for r in res2.results] == [StepOutcome.SUCCESS, StepOutcome.SUCCESS]


def test_cli_end_to_end_init_plan_apply_and_ticket_md(tmp_path: Path, capsys) -> None:
    runbook_path = tmp_path / "offboard.json"
    state_path = tmp_path / "state.db"
    ticket_md_path = tmp_path / "ticket-note.md"

    rc = cli_main(["init-sample", "--out", str(runbook_path)])
    assert rc == 0
    assert runbook_path.exists()

    rc = cli_main(["plan", "--runbook", str(runbook_path), "--state", str(state_path), "--json"])
    assert rc == 0
    captured = capsys.readouterr().out
    plan_json = json.loads(captured.splitlines()[-1] if False else captured[captured.find("{"):])
    assert plan_json["summary"]["requiring_approval"] == 4

    # Without --auto-approve, CLI returns exit code 2
    rc = cli_main(
        [
            "apply",
            "--runbook",
            str(runbook_path),
            "--state",
            str(state_path),
            "--non-interactive",
        ]
    )
    assert rc == 2

    # With --auto-approve and --ticket-md, CLI returns 0 and writes Markdown note
    rc = cli_main(
        [
            "apply",
            "--runbook",
            str(runbook_path),
            "--state",
            str(state_path),
            "--auto-approve",
            "--ticket-md",
            str(ticket_md_path),
        ]
    )
    assert rc == 0
    assert ticket_md_path.exists()
    md = ticket_md_path.read_text(encoding="utf-8")
    assert "## PSA Runbook Execution Note: PSA-1042" in md
    assert "**COMPLETED**" in md
    assert "`entra-revoke-sessions`" in md
    assert "`rmm-wipe-device`" in md
