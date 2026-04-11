"""Unit tests for runbook_ops.models."""

import pytest

from runbook_ops.models import (
    Runbook,
    RunbookValidationError,
    Step,
    build_sample_offboarding_runbook,
    build_sample_onboarding_runbook,
)


def test_sample_offboarding_runbook_valid_and_has_destructive_steps() -> None:
    rb = build_sample_offboarding_runbook()
    ordered = rb.validate(valid_adapters={"m365", "rmm", "mfa", "psa"})
    assert len(ordered) == len(rb.steps)

    destructive_actions = {s.action for s in ordered if s.destructive}
    assert "revoke_sessions" in destructive_actions
    assert "convert_mailbox_shared" in destructive_actions
    assert "wipe_device" in destructive_actions
    assert "revoke_mfa_tokens" in destructive_actions


def test_sample_onboarding_runbook_valid() -> None:
    rb = build_sample_onboarding_runbook()
    ordered = rb.validate(valid_adapters={"m365", "rmm", "mfa", "psa"})
    assert len(ordered) == len(rb.steps)
    assert ordered[0].id == "psa-ack-ticket"


def test_topological_sort_respects_dependencies() -> None:
    rb = Runbook(
        id="rb-topo",
        name="Topo Test",
        workflow_type="offboarding",
        client="Acme",
        target_user="u@acme.com",
        ticket_id="PSA-1",
        steps=[
            Step(
                id="step-b",
                name="Second",
                adapter="m365",
                action="revoke_sessions",
                depends_on=["step-a"],
            ),
            Step(
                id="step-a",
                name="First",
                adapter="m365",
                action="disable_user",
            ),
        ],
    )
    ordered = rb.validate()
    assert [s.id for s in ordered] == ["step-a", "step-b"]


def test_cycle_detection_raises_validation_error() -> None:
    rb = Runbook(
        id="rb-cycle",
        name="Cycle",
        workflow_type="offboarding",
        client="Acme",
        target_user="u@acme.com",
        ticket_id="PSA-1",
        steps=[
            Step(id="a", name="A", adapter="m365", action="disable_user", depends_on=["b"]),
            Step(id="b", name="B", adapter="m365", action="revoke_sessions", depends_on=["a"]),
        ],
    )
    with pytest.raises(RunbookValidationError, match="cyclic dependency"):
        rb.validate()


def test_duplicate_step_id_raises_validation_error() -> None:
    rb = Runbook(
        id="rb-dup",
        name="Dup",
        workflow_type="offboarding",
        client="Acme",
        target_user="u@acme.com",
        ticket_id="PSA-1",
        steps=[
            Step(id="a", name="A1", adapter="m365", action="disable_user"),
            Step(id="a", name="A2", adapter="m365", action="revoke_sessions"),
        ],
    )
    with pytest.raises(RunbookValidationError, match="Duplicate step id"):
        rb.validate()


def test_fingerprint_changes_when_params_change() -> None:
    s1 = Step(id="s1", name="N", adapter="m365", action="disable_user", params={"upn": "a@b.com"})
    s2 = Step(id="s1", name="N", adapter="m365", action="disable_user", params={"upn": "c@d.com"})
    assert s1.fingerprint("rb1") == s1.fingerprint("rb1")
    assert s1.fingerprint("rb1") != s2.fingerprint("rb1")
