"""Deterministic rendering with no I/O or investigation capabilities."""

import json
from typing import Final

from .projection import InvestigationReport, Row


def render_json(report: InvestigationReport) -> str:
    return json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"


def _display(value: object) -> str:
    if value is None:
        return "unknown"
    if isinstance(value, list):
        return ", ".join(_display(item) for item in value) or "none"
    if isinstance(value, str):
        # Quote controls, line separators and bidirectional format characters.
        return ascii(value)[1:-1]
    return str(value)


def _row(row: Row) -> str:
    lines = [""]
    for key, value in row.items():
        if value is None and key not in ("input_tokens", "output_tokens", "test_count"):
            continue
        field = f"{key}={_display(value)}"
        if lines[-1] and len(lines[-1]) + len(field) > 86:
            lines.append(field)
        else:
            lines[-1] = f"{lines[-1]}  {field}" if lines[-1] else field
    return "\n      ".join(lines)


def render_text(report: InvestigationReport) -> str:
    inv = report["investigation"]
    outcome = inv["diagnostic_outcome"]
    lines = [
        "RootCause investigation report",
        "SYNTHETIC / SCRIPTED",
        *report["limitations"],
        "",
        f"Investigation       {_display(inv['id'])}",
        f"Provenance          {_row(inv['provenance'])}",
        f"Lifecycle           {inv['lifecycle_state'].upper()}",
        f"Diagnostic outcome  {outcome.upper() if outcome else 'None'}",
        f"Stopping reason     {_display(inv['stopping_reason'])}",
        "",
        "Published findings",
    ]
    for dim, f in report["findings"].items():
        lines.append(f"{dim.title():20}{f['status'].upper()}")
        if f["details"] is None:
            lines.append("  Terminal assessment details unavailable")
        else:
            for key, value in f["details"].items():
                if key != "status" and value is not None:
                    lines.append(
                        f"  {key.replace('_', ' ').title():18}{_display(value)}"
                    )
    r = report["resources"]
    limits = r["limits"]
    lines.extend(
        [
            "",
            "Resources",
            f"Execution attempts  {r['execution_attempts']} / {limits['max_execution_attempts']}",
            f"Reasoning calls     {r['model_calls']} / {limits['max_model_calls']}",
            f"Scripted elapsed    {r['elapsed_ms']} / {limits['max_wall_time_ms']} ms",
            f"Attempt limit       {limits['max_execution_duration_ms']} ms",
            f"Call token limits   {limits['max_model_input_tokens']} in / {limits['max_model_output_tokens']} out",
            f"Wall overrun        {r['wall_overrun']}",
            f"Tokens (in / out)   {_display(r['input_tokens'])} / {_display(r['output_tokens'])}",
            f"Cost                {_display(r['cost'])}",
        ]
    )

    def section(title: str, rows: list[Row]) -> None:
        lines.extend(["", title])
        lines.extend(["  " + _row(row) for row in rows] or ["  None recorded"])

    ctx = report["verification_context"]
    section("Model proposals", report["hypotheses"])
    section("Experiment plans", report["experiments"])
    section("Independent fixture expectations", ctx["declarations"])
    section("Observed results", report["results"])
    section("Comparison context", [ctx["comparison"]])
    section("Observed identities", ctx["observed_identities"])
    section("Evidence catalog", report["evidence"])
    history = report["history"]
    section(
        "Lifecycle history" + (" (partial)" if history["partial_lifecycle"] else ""),
        history["lifecycle"],
    )
    section("Coordination decisions", history["coordination"])
    section("Settlements (scripted ms)", history["settlements"])
    lines.extend(["", "Assessment history (retained evaluations)"])
    if not history["assessments"]:
        lines.append("  None recorded")
    dimensions: Final = ("localization", "mechanism", "remediation")
    previous: dict[str, Row] = {}
    for index, a in enumerate(history["assessments"], 1):
        lines.append(
            f"  {index}. {a['diagnostic_outcome'].upper()}  localization={a['localization']['status']}  mechanism={a['mechanism']['status']}  remediation={a['remediation']['status']}"
        )
        for dimension in dimensions:
            detail = a[dimension]
            if previous.get(dimension) != detail:
                lines.append(f"    {dimension.title()}  " + _row(detail))
                previous[dimension] = detail
        for h in a["hypotheses"]:
            lines.append("    Hypothesis  " + _row(h))
        for obs in a["observations"]:
            lines.append("    Comparison  " + _row(obs))
    return "\n".join(lines) + "\n"
