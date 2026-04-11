"""Pluggable MSP system adapters with safe local simulation and dry-run support."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import os
from typing import Any


@dataclass(frozen=True)
class ExecutionContext:
    """Contextual metadata passed to adapters during step execution."""

    client: str
    target_user: str
    ticket_id: str
    dry_run: bool = False


@dataclass(frozen=True)
class AdapterResponse:
    """Standardized response returned by an adapter action."""

    ok: bool
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class AdapterError(RuntimeError):
    """Raised when an adapter is misconfigured or receives an unsupported action."""


class BaseAdapter(ABC):
    """Abstract base class for pluggable MSP runbook adapters."""

    name: str
    env_credential_keys: tuple[str, ...] = ()
    supported_actions: dict[str, str] = {}

    def has_live_credentials(self) -> bool:
        """Return True if all required live API credential env vars are present."""
        if not self.env_credential_keys:
            return False
        return all(bool(os.environ.get(key)) for key in self.env_credential_keys)

    def execute(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
    ) -> AdapterResponse:
        """Validate action and execute in dry-run, live, or local simulation mode."""
        if action not in self.supported_actions:
            raise AdapterError(
                f"Adapter '{self.name}' does not support action '{action}'. "
                f"Supported: {sorted(self.supported_actions)}"
            )

        summary_verb = self.supported_actions[action]
        if context.dry_run:
            return AdapterResponse(
                ok=True,
                message=f"[DRY-RUN] Would {summary_verb} for {context.target_user}",
                details={
                    "adapter": self.name,
                    "action": action,
                    "mode": "dry_run",
                    "params": params,
                },
            )

        if self.has_live_credentials():
            return self._execute_live(action, params, context)

        return self._execute_simulated(action, params, context, summary_verb)

    def _execute_live(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
    ) -> AdapterResponse:
        """Hook for subclasses to call live vendor APIs when credentials exist."""
        # Default safe fallback if a subclass does not override live transport.
        return self._execute_simulated(
            action,
            params,
            context,
            self.supported_actions[action],
        )

    @abstractmethod
    def _execute_simulated(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
        summary_verb: str,
    ) -> AdapterResponse:
        """Execute a deterministic, side-effect-free local simulation."""


class M365EntraAdapter(BaseAdapter):
    """Adapter for Microsoft 365 & Entra ID (Azure AD) identity and mailbox actions."""

    name = "m365"
    env_credential_keys = ("M365_TENANT_ID", "M365_CLIENT_ID", "M365_CLIENT_SECRET")
    supported_actions = {
        "disable_user": "block Entra ID sign-in",
        "revoke_sessions": "revoke all Entra ID refresh tokens",
        "set_oof_reply": "configure Exchange Online Out-of-Office auto-reply",
        "convert_mailbox_shared": "convert mailbox to Shared Mailbox",
        "remove_licenses": "remove assigned M365 licenses",
        "create_user": "provision Entra ID user account",
        "assign_licenses": "assign M365 licenses",
        "add_to_groups": "add user to Entra ID security groups",
    }

    def _execute_simulated(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
        summary_verb: str,
    ) -> AdapterResponse:
        upn = params.get("upn", context.target_user)
        return AdapterResponse(
            ok=True,
            message=f"[SIMULATED:M365] Completed '{summary_verb}' for {upn}",
            details={
                "adapter": self.name,
                "action": action,
                "mode": "local_simulation",
                "upn": upn,
                "params": params,
            },
        )


class RMMAdapter(BaseAdapter):
    """Adapter for Remote Monitoring & Management (RMM) endpoint actions."""

    name = "rmm"
    env_credential_keys = ("RMM_API_URL", "RMM_API_TOKEN")
    supported_actions = {
        "lock_device": "lock managed workstation",
        "wipe_device": "initiate remote device wipe",
        "offboard_agent": "uninstall RMM agent from endpoint",
        "enroll_device": "enroll workstation into RMM",
        "deploy_baseline_software": "deploy baseline software bundle",
    }

    def _execute_simulated(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
        summary_verb: str,
    ) -> AdapterResponse:
        device_id = params.get("device_id", "UNKNOWN-DEVICE")
        return AdapterResponse(
            ok=True,
            message=f"[SIMULATED:RMM] Completed '{summary_verb}' on {device_id}",
            details={
                "adapter": self.name,
                "action": action,
                "mode": "local_simulation",
                "device_id": device_id,
                "params": params,
            },
        )


class MFAAdapter(BaseAdapter):
    """Adapter for Multi-Factor Authentication (Entra MFA / Duo / Okta) actions."""

    name = "mfa"
    env_credential_keys = ("MFA_API_HOST", "MFA_API_KEY")
    supported_actions = {
        "revoke_mfa_tokens": "revoke registered MFA tokens and sessions",
        "remove_hardware_tokens": "unassign hardware MFA tokens",
        "enforce_mfa_policy": "enforce conditional access MFA policy",
        "send_enrollment_invite": "send MFA enrollment invitation",
    }

    def _execute_simulated(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
        summary_verb: str,
    ) -> AdapterResponse:
        upn = params.get("upn", context.target_user)
        provider = params.get("provider", "EntraMFA")
        return AdapterResponse(
            ok=True,
            message=f"[SIMULATED:MFA] Completed '{summary_verb}' for {upn} ({provider})",
            details={
                "adapter": self.name,
                "action": action,
                "mode": "local_simulation",
                "upn": upn,
                "provider": provider,
                "params": params,
            },
        )


class PSAAdapter(BaseAdapter):
    """Adapter for Professional Services Automation (ConnectWise / Autotask / HaloPSA)."""

    name = "psa"
    env_credential_keys = ("PSA_API_URL", "PSA_API_KEY")
    supported_actions = {
        "update_ticket_status": "update PSA ticket status",
        "post_internal_note": "post internal note to PSA ticket",
        "stop_recurring_billing": "remove user seat from PSA recurring billing",
        "create_billing_item": "add user seat to PSA recurring billing",
    }

    def _execute_simulated(
        self,
        action: str,
        params: dict[str, Any],
        context: ExecutionContext,
        summary_verb: str,
    ) -> AdapterResponse:
        ticket_id = params.get("ticket_id", context.ticket_id)
        return AdapterResponse(
            ok=True,
            message=f"[SIMULATED:PSA] Completed '{summary_verb}' on ticket {ticket_id}",
            details={
                "adapter": self.name,
                "action": action,
                "mode": "local_simulation",
                "ticket_id": ticket_id,
                "params": params,
            },
        )


class AdapterRegistry:
    """Registry mapping adapter names to concrete adapter instances."""

    def __init__(self, adapters: list[BaseAdapter] | None = None) -> None:
        self._adapters: dict[str, BaseAdapter] = {}
        defaults = adapters if adapters is not None else [
            M365EntraAdapter(),
            RMMAdapter(),
            MFAAdapter(),
            PSAAdapter(),
        ]
        for adapter in defaults:
            self.register(adapter)

    def register(self, adapter: BaseAdapter) -> None:
        """Register or replace an adapter by its name."""
        self._adapters[adapter.name] = adapter

    def get(self, name: str) -> BaseAdapter:
        """Retrieve a registered adapter or raise AdapterError."""
        if name not in self._adapters:
            raise AdapterError(f"No adapter registered for '{name}'.")
        return self._adapters[name]

    @property
    def adapter_names(self) -> set[str]:
        """Return all registered adapter names."""
        return set(self._adapters.keys())
