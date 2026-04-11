"""Command-line interface for runbook-ops."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Sequence

from runbook_ops import __version__
from runbook_ops.engine import RunbookEngine, StateStore
from runbook_ops.models import (
    Runbook,
    RunbookValidationError,
    Step,
    build_sample_offboarding_runbook,
    build_sample_onboarding_runbook,
)
from runbook_ops.report import (
    format_apply_text,
    format_plan_json,
    format_plan_text,
    generate_ticket_markdown,
)


def build_parser() -> argparse.ArgumentParser:
    """Construct the top-level CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="runbook-ops",
        description="Idempotent Runbook-as-Code Engine for MSP Client Onboarding & Employee Offboarding.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # init-sample
    init_p = subparsers.add_parser(
        "init-sample",
        help="Generate a sample MSP offboarding or onboarding runbook JSON.",
    )
    init_p.add_argument(
        "--out",
        default="offboard.json",
        help="Output JSON file path (default: offboard.json).",
    )
    init_p.add_argument(
        "--type",
        choices=("offboarding", "onboarding"),
        default="offboarding",
        help="Workflow type to generate (default: offboarding).",
    )
    init_p.add_argument(
        "--client",
        default="Acme Corp",
        help="MSP client organization name (default: Acme Corp).",
    )
    init_p.add_argument(
        "--user",
        default=None,
        help="Target user UPN/email.",
    )
    init_p.add_argument(
        "--ticket",
        default=None,
        help="PSA ticket ID (e.g. PSA-1042).",
    )

    # plan
    plan_p = subparsers.add_parser(
        "plan",
        help="Show a Terraform-style dry-run plan against state.db.",
    )
    plan_p.add_argument(
        "--runbook",
        required=True,
        help="Path to the runbook JSON file.",
    )
    plan_p.add_argument(
        "--state",
        default="state.db",
        help="Path to SQLite state database (default: state.db).",
    )
    plan_p.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Output the plan in machine-readable JSON format.",
    )

    # apply
    apply_p = subparsers.add_parser(
        "apply",
        help="Execute runbook steps idempotently with approval gates.",
    )
    apply_p.add_argument(
        "--runbook",
        required=True,
        help="Path to the runbook JSON file.",
    )
    apply_p.add_argument(
        "--state",
        default="state.db",
        help="Path to SQLite state database (default: state.db).",
    )
    apply_p.add_argument(
        "--auto-approve",
        action="store_true",
        help="Approve destructive steps automatically without prompting.",
    )
    apply_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate execution without mutating adapters or state.db.",
    )
    apply_p.add_argument(
        "--ticket-md",
        default=None,
        help="Optional path to write a timestamped PSA ticket note in Markdown.",
    )
    apply_p.add_argument(
        "--non-interactive",
        action="store_true",
        help="Never prompt on stdin for destructive step approval.",
    )

    return parser


def _prompt_approval(step: Step) -> bool:
    """Prompt an interactive operator to approve a destructive step."""
    prompt = (
        f"\n[APPROVAL GATE] Destructive step '{step.id}' ({step.adapter}.{step.action})\n"
        f"  Description: {step.name}\n"
        f"  Params:      {json.dumps(step.params)}\n"
        "Approve execution? [y/N]: "
    )
    try:
        answer = input(prompt).strip().lower()
    except EOFError:
        return False
    return answer in ("y", "yes")


def _cmd_init_sample(args: argparse.Namespace) -> int:
    if args.type == "onboarding":
        runbook = build_sample_onboarding_runbook(
            client=args.client,
            target_user=args.user or "alex.rivera@acmecorp.com",
            ticket_id=args.ticket or "PSA-1099",
        )
    else:
        runbook = build_sample_offboarding_runbook(
            client=args.client,
            target_user=args.user or "jane.doe@acmecorp.com",
            ticket_id=args.ticket or "PSA-1042",
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(runbook.to_dict(), indent=2) + "\n", encoding="utf-8")
    print(f"Generated sample {args.type} runbook at {out_path}")
    return 0


def _cmd_plan(args: argparse.Namespace) -> int:
    runbook = Runbook.from_json_file(args.runbook)
    store = StateStore(args.state)
    engine = RunbookEngine(state_store=store)
    plan = engine.plan(runbook)
    if args.json_output:
        print(format_plan_json(plan))
    else:
        print(format_plan_text(plan))
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    runbook = Runbook.from_json_file(args.runbook)
    store = StateStore(args.state)
    engine = RunbookEngine(state_store=store)

    approval_cb = None
    if not args.auto_approve and not args.dry_run and not args.non_interactive and sys.stdin.isatty():
        approval_cb = _prompt_approval

    result = engine.apply(
        runbook=runbook,
        auto_approve=args.auto_approve,
        dry_run=args.dry_run,
        approval_callback=approval_cb,
    )

    print(format_apply_text(result))

    if args.ticket_md:
        md_path = Path(args.ticket_md)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(generate_ticket_markdown(result), encoding="utf-8")
        print(f"\nPSA ticket note written to {md_path}")

    if result.failed:
        return 1
    if result.approval_blocked:
        return 2
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for runbook-ops."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "init-sample":
            return _cmd_init_sample(args)
        if args.command == "plan":
            return _cmd_plan(args)
        if args.command == "apply":
            return _cmd_apply(args)
    except (FileNotFoundError, json.JSONDecodeError, RunbookValidationError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
