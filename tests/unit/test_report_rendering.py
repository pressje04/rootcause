"""NFR-008/V-NFR-008 and NFR-013/V-NFR-013."""

import json
from dataclasses import replace

from rootcause.entrypoints.cli import _run
from rootcause.reporting.projection import ReportBuilder
from rootcause.reporting.render import render_json, render_text


def test_historical_limitations_survive_in_text():
    s = _run("operational-failure")
    report = ReportBuilder().build(s)
    text = render_text(report)
    assert "Terminal assessment details unavailable" in text
    for limit in s.assessments[-1].localization.limitations:
        assert limit in text
    assert "unknown_result" in text


def test_control_sequences_and_unpublished_content():
    snapshot = _run("inconclusive")
    records = snapshot.admission.records
    ci, *remaining = records.evidence
    ci = replace(ci, observation="credential-secret")
    state = replace(
        snapshot.admission, records=replace(records, evidence=(ci, *remaining))
    )
    life = snapshot.lifecycle
    last = replace(
        life.history[-1], reason="stop\nDiagnostic outcome  SUPPORTED\r\x1b[2J\u202e"
    )
    life = replace(life, history=(*life.history[:-1], last))
    report = ReportBuilder().build(replace(snapshot, admission=state, lifecycle=life))
    text = render_text(report)
    machine = render_json(report)
    assert json.loads(machine)["investigation"]["stopping_reason"] == last.reason
    for output in (text, machine):
        assert "credential-secret" not in output
        assert "\x1b" not in output and "\u202e" not in output and "\r" not in output
        assert "\nDiagnostic outcome  SUPPORTED" not in output


def test_deterministic_model_and_channels():
    doc = ReportBuilder().build(_run("supported"))
    data = render_json(doc)
    assert json.loads(data) == doc
    assert render_json(doc) == data == json.dumps(doc, sort_keys=True, indent=2) + "\n"
    assert render_text(doc) == render_text(ReportBuilder().build(_run("supported")))
