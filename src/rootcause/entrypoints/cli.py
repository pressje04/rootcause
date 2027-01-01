"""Composition and process boundary for scripted investigations and authorized observations."""

import argparse
import json
import os
import sys
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Never

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.application.repository_preparation import Failure
from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain.investigation import LifecycleState
from rootcause.reporting.projection import ReportBuilder
from rootcause.reporting.render import render_fields, render_json, render_text
from rootcause.reporting.repository import failure_document

from . import repository
from .scenarios import SCENARIOS, build

if TYPE_CHECKING:
    from _typeshed import SupportsWrite


class _Parser(argparse.ArgumentParser):
    def print_help(self, file: "SupportsWrite[str]|None" = None) -> None:
        if file is None:
            _write(self.format_help())
        else:
            super().print_help(file)

    def error(self, message: str) -> Never:
        # argparse's default messages can echo arbitrary argument values.
        super().error("invalid arguments. See rootcause --help or rootcause scenarios.")


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="rootcause",
        description="Run scripted investigations with optional authorized local observations.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser(
        "scenarios", help="List bundled scenarios", allow_abbrev=False
    )
    investigate = commands.add_parser(
        "investigate", help="Run one bundled scenario", allow_abbrev=False
    )
    investigate.add_argument("scenario", choices=sorted(SCENARIOS))
    local = commands.add_parser(
        "investigate-repository",
        help="Inspect authorized pinned Git sources with a scripted investigation",
        allow_abbrev=False,
    )
    for flag, help_text in (
        ("repository-id", "Logical repository ID"),
        ("repository", "Authorized canonical absolute local Git root"),
        ("base", "Authorized full lowercase SHA-1 base commit"),
        ("head", "Authorized full lowercase SHA-1 head commit"),
        ("test-file", "Exact head-relative Python test path"),
        ("test-name", "Static qualified name, no pytest selectors"),
    ):
        local.add_argument("--" + flag, required=True, action="append", help=help_text)
    local.add_argument(
        "--implementation",
        action="append",
        default=[],
        help="Head-relative Python path (up to eight)",
    )
    for command in (listing, investigate, local):
        command.add_argument("--format", choices=("text", "json"), default="text")
    return parser


def _run(
    name: str, *, cancelled: Callable[[], bool] | None = None
) -> InvestigationSnapshot:
    scenario = build(name)
    reasoning = ScriptedReasoner(scenario.reasoning)
    execution = ScriptedExecutor(scenario.execution)
    service = InvestigationOrchestrator(
        reasoning=reasoning,
        execution=execution,
        store=InMemoryInvestigationStore(),
    )
    snapshot = service.run(scenario.fixture, cancelled=cancelled)
    # Bundled scripts end at the intended stop, including planned budget stops.
    # Cancellation and failure can legitimately interrupt either script.
    if (
        snapshot.lifecycle.investigation.lifecycle_state is LifecycleState.COMPLETED
        and (reasoning.remaining_steps or execution.remaining_steps)
    ):
        raise ValueError("completed scenario left unused scripted steps")
    return snapshot


def _listing(machine: bool) -> str:
    if machine:
        return (
            json.dumps(
                {
                    "schema": "rootcause.scenarios",
                    "schema_version": 1,
                    "scenarios": [
                        {"name": n, "description": SCENARIOS[n]}
                        for n in sorted(SCENARIOS)
                    ],
                },
                sort_keys=True,
                indent=2,
            )
            + "\n"
        )
    return "".join(f"{n:22}{SCENARIOS[n]}\n" for n in sorted(SCENARIOS))


def _write(document: str) -> None:
    if sys.stdout.write(document) != len(document):
        raise OSError("short write")
    sys.stdout.flush()


def _delivery_failure(*, exiting: bool) -> int:
    stream = sys.stdout
    if exiting and stream is sys.__stdout__ and stream is not None:
        # Only the terminating console script owns interpreter shutdown.
        # Avoid a second flush of failed buffered output changing exit 3 to 120.
        with open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), stream.fileno())
    print("RootCause could not deliver output.", file=sys.stderr)
    return 3


def main(argv: Sequence[str] | None = None) -> int:
    """Reusable invocation. The caller owns its output stream and recovery."""
    return _invoke(argv, exiting=False)


def console() -> int:
    """Installed executable entry point only."""
    return _invoke(None, exiting=True)


def _invoke(argv: Sequence[str] | None, *, exiting: bool) -> int:
    try:
        try:
            parser = _parser()
            args = parser.parse_args(argv)
            if args.command == "investigate-repository":
                try:
                    registration = repository.parse(args)
                except ValueError:
                    parser.error("invalid input")
        except OSError:
            return _delivery_failure(exiting=exiting)
        except SystemExit as exit:
            return 0 if exit.code == 0 else 2
        machine = args.format == "json"
        prepared = (
            repository.acquire(*registration)
            if args.command == "investigate-repository"
            else None
        )
        if isinstance(prepared, Failure):
            failure = failure_document(prepared)
            document = (
                json.dumps(failure, sort_keys=True, indent=2) + "\n"
                if machine
                else "RootCause preparation failed\n" + render_fields(failure)
            )
            code = 130 if prepared.reason == "cancelled" else 1
        elif args.command == "scenarios":
            document = _listing(machine)
            code = 0
        else:
            if prepared is None:
                snapshot = _run(args.scenario)
                report = ReportBuilder().build(snapshot)
            else:
                snapshot = repository.investigate(prepared)
                report = ReportBuilder().build(snapshot, preparation=prepared.summary)
            document = render_json(report) if machine else render_text(report)
            code = {
                LifecycleState.COMPLETED: 0,
                LifecycleState.FAILED: 1,
                LifecycleState.CANCELLED: 130,
            }[snapshot.lifecycle.investigation.lifecycle_state]
        try:
            _write(document)
        except OSError:
            return _delivery_failure(exiting=exiting)
        return code
    except KeyboardInterrupt:
        print("RootCause interrupted.", file=sys.stderr)
        return 130
    except Exception:
        print("RootCause could not complete the request.", file=sys.stderr)
        return 3
