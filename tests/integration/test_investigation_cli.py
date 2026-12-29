"""Installed synthetic fixture to report. FR-014/V-FR-014, NFR-012/V-NFR-012."""

import json
import os
import subprocess
import sysconfig
from pathlib import Path

import pytest


def executable():
    exe = Path(sysconfig.get_path("scripts")) / (
        "rootcause.exe" if os.name == "nt" else "rootcause"
    )
    assert exe.is_file()
    return exe


def invoke(cwd, *args):
    return subprocess.run(
        [executable(), *args], cwd=cwd, capture_output=True, text=True, timeout=10
    )


@pytest.mark.parametrize(
    "scenario,code,state,outcome,reason,statuses",
    [
        (
            "supported",
            0,
            "completed",
            "supported",
            "verification_complete",
            ("supported", "supported"),
        ),
        (
            "inconclusive",
            0,
            "completed",
            "inconclusive",
            "reproduction_other_failure",
            ("inconclusive", "not_evaluated"),
        ),
        (
            "budget-exhausted",
            0,
            "completed",
            "partial",
            "executions_exhausted",
            ("supported", "not_evaluated"),
        ),
        (
            "operational-failure",
            1,
            "failed",
            "operational_error",
            "executor_unavailable",
            ("inconclusive", "not_evaluated"),
        ),
    ],
)
def test_installed(tmp_path, scenario, code, state, outcome, reason, statuses):
    args = ("investigate", scenario)
    text = invoke(tmp_path, *args)
    result = invoke(tmp_path, *args, "--format", "json")
    assert result.returncode == text.returncode == code
    assert result.stderr == text.stderr == ""
    assert result.stdout == invoke(tmp_path, *args, "--format", "json").stdout
    doc = json.loads(result.stdout)
    assert (
        doc["schema"] == "rootcause.investigation-report" and doc["schema_version"] == 1
    )
    inv = doc["investigation"]
    assert inv["provenance"]["kind"] == "synthetic"
    assert (
        inv["lifecycle_state"],
        inv["diagnostic_outcome"],
        inv["stopping_reason"],
    ) == (state, outcome, reason)
    assert reason in text.stdout and "SYNTHETIC" in text.stdout
    assert "Diagnostic outcome  " + outcome.upper() in text.stdout
    for dim, value in zip(
        ("localization", "mechanism", "remediation"),
        (*statuses, "not_evaluated"),
        strict=True,
    ):
        assert doc["findings"][dim]["status"] == value
        assert f"{dim.title():20}{value.upper()}" in text.stdout
    evidence = {e["id"] for e in doc["evidence"]}
    results = {r["id"] for r in doc["results"]}
    assert doc["history"]["lifecycle"][-1]["reason"] == reason
    for assessment in doc["history"]["assessments"]:
        for f in [
            assessment["localization"],
            assessment["mechanism"],
            assessment["remediation"],
            *assessment["hypotheses"],
        ]:
            assert evidence.issuperset(f["evidence_refs"])
            assert results.issuperset(f["result_refs"])
    if scenario == "supported":
        assert "execution-6" in doc["findings"]["mechanism"]["details"]["evidence_refs"]
        assert "Whole intervention only" in text.stdout
        assert "r6" in text.stdout
    if code == 1:
        assert not doc["results"]
        assert doc["history"]["settlements"][0]["observation"] == "unknown"


def test_discovery(tmp_path):
    assert "investigate" in invoke(tmp_path, "--help").stdout
    result = invoke(tmp_path, "scenarios", "--format", "json")
    assert result.returncode == 0 and result.stderr == ""
    data = json.loads(result.stdout)
    assert data["schema"] == "rootcause.scenarios" and data["schema_version"] == 1
    assert [s["name"] for s in data["scenarios"]] == [
        "budget-exhausted",
        "inconclusive",
        "operational-failure",
        "supported",
    ]
    assert "supported" in invoke(tmp_path, "scenarios").stdout


@pytest.mark.parametrize(
    "args",
    [["scenarios"], ["--help"], ["investigate", "supported", "--format", "json"]],
)
def test_closed_pipe(tmp_path, args):
    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, "wb") as sink:
        result = subprocess.run(
            [executable(), *args],
            cwd=tmp_path,
            stdout=sink,
            stderr=subprocess.PIPE,
            timeout=10,
        )
    assert result.returncode == 3
    assert result.stderr == b"RootCause could not deliver output.\n"


def test_embedded_main_preserves_original_stdout(tmp_path):
    import sys

    program = """
import sys
from unittest.mock import patch
from rootcause.entrypoints.cli import main

with patch.object(sys.stdout, "write", side_effect=OSError("private")):
    assert main(["scenarios"]) == 3
print("caller still owns stdout")
"""
    result = subprocess.run(
        [sys.executable, "-I", "-c", program],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0
    assert result.stderr == "RootCause could not deliver output.\n"
    assert result.stdout == "caller still owns stdout\n"
