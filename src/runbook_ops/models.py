"""Data models, validation, and sample runbook builders for runbook-ops."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import hashlib
import json
from typing import Any


class RunbookValidationError(ValueError):
    """Raised when a runbook definition is structurally or semantically invalid."""


class PlanStatus(str, Enum):
    """Terraform-style planned state for a single runbook step."""

    NOOP_COMPLETED = "completed"
    WILL_EXECUTE = "execute"
    REQUIRES_APPROVAL = "approval_required"


class StepOutcome(str, Enum):
    """Outcome of a step during runbook apply."""

    SUCCESS = "success"
    SKIPPED_IDEMPOTENT = "skipped_idempotent"
    SKIPPED_UNAPPROVED = "skipped_unapproved"
    SKIPPED_DEPENDENCY = "skipped_dependency"
    DRY_RUN = "dry_run"
    FAILED = "failed"


@dataclass(frozen=True)
class Step:
    """Single idempotent unit of work within a runbook."""

    id: str
    name: str
    adapter: str
    action: str
    params: dict[str, Any] = field(default_factory=dict)
    destructive: bool = False
    depends_on: list[str] = field(default_factory=list)
    idempotency_key: str | None = None

    def fingerprint(self, runbook_id: str) -> str:
        """Compute a deterministic SHA-256 fingerprint for idempotency tracking."""
        payload = {
            "runbook_id": runbook_id,
            "step_id": self.id,
            "adapter": self.adapter,
            "action": self.action,
            "params": self.params,
            "idempotency_key": self.idempotency_key,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        """Serialize step to a JSON-compatible dictionary."""
        data: dict[str, Any] = {
            "id": self.id,
            "name": self.name,
            "adapter": self.adapter,
            "action": self.action,
            "params": self.params,
            "destructive": self.destructive,
        }
        if self.depends_on:
            data["depends_on"] = list(self.depends_on)
        if self.idempotency_key is not None:
            data["idempotency_key"] = self.idempotency_key
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Step:
        """Deserialize a Step from a dictionary."""
        for required in ("id", "name", "adapter", "action"):
            if required not in data or not isinstance(data[required], str) or not data[required].strip():
                raise RunbookValidationError(f"Step missing valid required field '{required}'.")
        params = data.get("params", {})
        if not isinstance(params, dict):
            raise RunbookValidationError(f"Step '{data['id']}' field 'params' must be an object.")
        depends_on = data.get("depends_on", [])
        if not isinstance(depends_on, list) or not all(isinstance(d, str) for d in depends_on):
            raise RunbookValidationError(f"Step '{data['id']}' field 'depends_on' must be a list of strings.")
        return cls(
            id=data["id"].strip(),
            name=data["name"].strip(),
            adapter=data["adapter"].strip().lower(),
            action=data["action"].strip(),
            params=params,
            destructive=bool(data.get("destructive", False)),
            depends_on=depends_on,
            idempotency_key=data.get("idempotency_key"),
        )


@dataclass
class Runbook:
    """Runbook-as-Code definition for MSP onboarding or offboarding."""

    id: str
    name: str
    workflow_type: str
    client: str
    target_user: str
    ticket_id: str
    steps: list[Step]

    def validate(self, valid_adapters: set[str] | None = None) -> list[Step]:
        """Validate runbook integrity and return steps in topological execution order."""
        if not self.steps:
            raise RunbookValidationError("Runbook must contain at least one step.")

        seen_ids: dict[str, Step] = {}
        for step in self.steps:
            if step.id in seen_ids:
                raise RunbookValidationError(f"Duplicate step id '{step.id}'.")
            if valid_adapters is not None and step.adapter not in valid_adapters:
                raise RunbookValidationError(
                    f"Step '{step.id}' references unknown adapter '{step.adapter}'. "
                    f"Valid adapters: {sorted(valid_adapters)}"
                )
            seen_ids[step.id] = step

        for step in self.steps:
            for dep_id in step.depends_on:
                if dep_id == step.id:
                    raise RunbookValidationError(f"Step '{step.id}' cannot depend on itself.")
                if dep_id not in seen_ids:
                    raise RunbookValidationError(
                        f"Step '{step.id}' depends on unknown step '{dep_id}'."
                    )

        # Kahn's algorithm preserving original declaration order where possible
        in_degree: dict[str, int] = {s.id: len(s.depends_on) for s in self.steps}
        dependents: dict[str, list[str]] = {s.id: [] for s in self.steps}
        for s in self.steps:
            for dep_id in s.depends_on:
                dependents[dep_id].append(s.id)

        queue = [s.id for s in self.steps if in_degree[s.id] == 0]
        ordered: list[Step] = []
        while queue:
            current_id = queue.pop(0)
            ordered.append(seen_ids[current_id])
            for nxt in dependents[current_id]:
                in_degree[nxt] -= 1
                if in_degree[nxt] == 0:
                    queue.append(nxt)

        if len(ordered) != len(self.steps):
            raise RunbookValidationError("Runbook contains a cyclic dependency in 'depends_on'.")
        return ordered

    def to_dict(self) -> dict[str, Any]:
        """Serialize runbook to a JSON-compatible dictionary."""
        return {
            "id": self.id,
            "name": self.name,
            "workflow_type": self.workflow_type,
            "client": self.client,
            "target_user": self.target_user,
            "ticket_id": self.ticket_id,
            "steps": [s.to_dict() for s in self.steps],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Runbook:
        """Deserialize a Runbook from a dictionary."""
        for required in ("id", "name", "workflow_type", "client", "target_user", "ticket_id"):
            if required not in data or not isinstance(data[required], str) or not data[required].strip():
                raise RunbookValidationError(f"Runbook missing valid required field '{required}'.")
        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list):
            raise RunbookValidationError("Runbook field 'steps' must be a list.")
        steps = [Step.from_dict(item) for item in raw_steps]
        return cls(
            id=data["id"].strip(),
            name=data["name"].strip(),
            workflow_type=data["workflow_type"].strip().lower(),
            client=data["client"].strip(),
            target_user=data["target_user"].strip(),
            ticket_id=data["ticket_id"].strip(),
            steps=steps,
        )

    @classmethod
    def from_json_file(cls, path: str) -> Runbook:
        """Load and parse a Runbook from a JSON file."""
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise RunbookValidationError("Runbook JSON root must be an object.")
        return cls.from_dict(data)


@dataclass(frozen=True)
class PlanItem:
    """Planned action for a single step."""

    step: Step
    status: PlanStatus
    fingerprint: str
    reason: str
    previous_run_at: str | None = None


@dataclass
class RunbookPlan:
    """Complete dry-run plan for a runbook."""

    runbook: Runbook
    items: list[PlanItem]

    @property
    def to_execute_count(self) -> int:
        return sum(1 for item in self.items if item.status == PlanStatus.WILL_EXECUTE)

    @property
    def approval_required_count(self) -> int:
        return sum(1 for item in self.items if item.status == PlanStatus.REQUIRES_APPROVAL)

    @property
    def completed_count(self) -> int:
        return sum(1 for item in self.items if item.status == PlanStatus.NOOP_COMPLETED)

    @property
    def has_pending_destructive(self) -> bool:
        return self.approval_required_count > 0


@dataclass(frozen=True)
class StepResult:
    """Execution result for a single step."""

    step_id: str
    step_name: str
    adapter: str
    action: str
    destructive: bool
    outcome: StepOutcome
    message: str
    details: dict[str, Any]
    started_at: str
    finished_at: str
    fingerprint: str


@dataclass
class ApplyResult:
    """Aggregate result of applying a runbook."""

    runbook: Runbook
    plan: RunbookPlan
    results: list[StepResult]
    dry_run: bool
    approval_blocked: bool
    failed: bool
    started_at: str
    finished_at: str


def build_sample_offboarding_runbook(
    client: str = "Acme Corp",
    target_user: str = "jane.doe@acmecorp.com",
    ticket_id: str = "PSA-1042",
) -> Runbook:
    """Build a realistic MSP employee offboarding runbook across M365/Entra, MFA, RMM, and PSA."""
    slug = target_user.split("@")[0].replace(".", "-")
    return Runbook(
        id=f"offboard-{slug}-{ticket_id.lower()}",
        name=f"MSP Employee Offboarding - {target_user}",
        workflow_type="offboarding",
        client=client,
        target_user=target_user,
        ticket_id=ticket_id,
        steps=[
            Step(
                id="psa-ack-ticket",
                name="Update PSA ticket to In Progress",
                adapter="psa",
                action="update_ticket_status",
                params={"ticket_id": ticket_id, "status": "In Progress"},
                destructive=False,
            ),
            Step(
                id="entra-disable-user",
                name="Block sign-in on Entra ID account",
                adapter="m365",
                action="disable_user",
                params={"upn": target_user, "account_enabled": False},
                destructive=False,
                depends_on=["psa-ack-ticket"],
            ),
            Step(
                id="entra-revoke-sessions",
                name="Revoke all active M365/Entra refresh tokens",
                adapter="m365",
                action="revoke_sessions",
                params={"upn": target_user},
                destructive=True,
                depends_on=["entra-disable-user"],
            ),
            Step(
                id="mfa-revoke-tokens",
                name="Revoke registered MFA methods and sessions",
                adapter="mfa",
                action="revoke_mfa_tokens",
                params={"upn": target_user, "provider": "EntraMFA"},
                destructive=True,
                depends_on=["entra-disable-user"],
            ),
            Step(
                id="m365-set-oof",
                name="Configure Out-of-Office auto-reply",
                adapter="m365",
                action="set_oof_reply",
                params={
                    "upn": target_user,
                    "reply_message": f"{target_user} is no longer with {client}. Please contact support@{client.lower().replace(' ', '')}.com.",
                },
                destructive=False,
                depends_on=["entra-revoke-sessions"],
            ),
            Step(
                id="m365-convert-shared",
                name="Convert user mailbox to Shared Mailbox",
                adapter="m365",
                action="convert_mailbox_shared",
                params={"upn": target_user, "grant_delegate": f"manager@{client.lower().replace(' ', '')}.com"},
                destructive=True,
                depends_on=["m365-set-oof"],
            ),
            Step(
                id="m365-remove-licenses",
                name="Reclaim paid M365 Business Premium licenses",
                adapter="m365",
                action="remove_licenses",
                params={"upn": target_user, "skus": ["M365_BUSINESS_PREMIUM"]},
                destructive=False,
                depends_on=["m365-convert-shared"],
            ),
            Step(
                id="rmm-lock-device",
                name="Lock primary workstation via RMM",
                adapter="rmm",
                action="lock_device",
                params={"device_id": f"WS-{slug.upper()}-01", "upn": target_user},
                destructive=False,
                depends_on=["entra-disable-user"],
            ),
            Step(
                id="rmm-wipe-device",
                name="Initiate remote wipe on managed endpoint",
                adapter="rmm",
                action="wipe_device",
                params={"device_id": f"WS-{slug.upper()}-01", "wipe_mode": "full_reset"},
                destructive=True,
                depends_on=["rmm-lock-device"],
            ),
            Step(
                id="psa-stop-billing",
                name="Adjust PSA recurring user seat billing",
                adapter="psa",
                action="stop_recurring_billing",
                params={"ticket_id": ticket_id, "client": client, "seat_user": target_user},
                destructive=False,
                depends_on=["m365-remove-licenses", "rmm-wipe-device"],
            ),
        ],
    )


def build_sample_onboarding_runbook(
    client: str = "Acme Corp",
    target_user: str = "alex.rivera@acmecorp.com",
    ticket_id: str = "PSA-1099",
) -> Runbook:
    """Build a realistic MSP employee onboarding runbook across M365/Entra, MFA, RMM, and PSA."""
    slug = target_user.split("@")[0].replace(".", "-")
    return Runbook(
        id=f"onboard-{slug}-{ticket_id.lower()}",
        name=f"MSP Employee Onboarding - {target_user}",
        workflow_type="onboarding",
        client=client,
        target_user=target_user,
        ticket_id=ticket_id,
        steps=[
            Step(
                id="psa-ack-ticket",
                name="Update PSA ticket to In Progress",
                adapter="psa",
                action="update_ticket_status",
                params={"ticket_id": ticket_id, "status": "In Progress"},
                destructive=False,
            ),
            Step(
                id="entra-create-user",
                name="Provision Entra ID user account",
                adapter="m365",
                action="create_user",
                params={"upn": target_user, "display_name": slug.replace("-", " ").title()},
                destructive=False,
                depends_on=["psa-ack-ticket"],
            ),
            Step(
                id="m365-assign-licenses",
                name="Assign M365 Business Premium license",
                adapter="m365",
                action="assign_licenses",
                params={"upn": target_user, "skus": ["M365_BUSINESS_PREMIUM"]},
                destructive=False,
                depends_on=["entra-create-user"],
            ),
            Step(
                id="mfa-enforce-policy",
                name="Enforce conditional access MFA policy",
                adapter="mfa",
                action="enforce_mfa_policy",
                params={"upn": target_user, "policy": "Require-Phishing-Resistant-MFA"},
                destructive=False,
                depends_on=["entra-create-user"],
            ),
            Step(
                id="rmm-enroll-device",
                name="Enroll workstation into RMM and deploy baseline software",
                adapter="rmm",
                action="enroll_device",
                params={"device_id": f"WS-{slug.upper()}-01", "profile": "Standard-Win11"},
                destructive=False,
                depends_on=["entra-create-user"],
            ),
            Step(
                id="psa-add-billing",
                name="Add user seat to PSA recurring agreement",
                adapter="psa",
                action="create_billing_item",
                params={"ticket_id": ticket_id, "client": client, "seat_user": target_user},
                destructive=False,
                depends_on=["m365-assign-licenses", "rmm-enroll-device"],
            ),
        ],
    )
