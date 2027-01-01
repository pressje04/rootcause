"""Reporting failure precedence and output isolation. NFR-013/V-NFR-013."""

import json

import pytest

from rootcause.entrypoints import cli

ARGS = ["investigate", "supported", "--format", "json"]


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["investigate"],
        ["investigate", "credential-secret"],
        ["scenarios", "--format", "xml"],
        ["scenarios", "--fo", "json"],
    ],
)
def test_usage(args, capsys):
    assert cli.main(args) == 2
    out, err = capsys.readouterr()
    assert not out and "usage:" in err and "credential-secret" not in err


@pytest.mark.parametrize(
    "where,exception,code",
    [
        ("_run", RuntimeError, 3),
        ("_run", KeyboardInterrupt, 130),
        ("render_json", ValueError, 3),
        ("_write", BrokenPipeError, 3),
        ("ReportBuilder.build", ValueError, 3),
    ],
)
def test_failure(monkeypatch, capsys, where, exception, code):
    def fail(*args):
        raise exception("credential-secret")

    monkeypatch.setattr("rootcause.entrypoints.cli." + where, fail)
    assert cli.main(ARGS) == code
    out, err = capsys.readouterr()
    assert not out and err and "credential-secret" not in err and "Traceback" not in err


def test_cancel(monkeypatch, capsys):
    s = cli._run("supported", cancelled=lambda: True)
    monkeypatch.setattr(cli, "_run", lambda name: s)
    assert cli.main(ARGS) == 130
    out, err = capsys.readouterr()
    assert not err and json.loads(out)["investigation"]["diagnostic_outcome"] is None


@pytest.mark.parametrize("failure", [True, False])
def test_exit_uses_terminal_state_even_with_supported_history(
    monkeypatch, capsys, failure
):
    from dataclasses import replace

    from rootcause.domain.investigation import DiagnosticOutcome, LifecycleState

    s = cli._run("supported")
    state = LifecycleState.FAILED if failure else LifecycleState.COMPLETED
    outcome = (
        DiagnosticOutcome.OPERATIONAL_ERROR
        if failure
        else DiagnosticOutcome.UNSUPPORTED
    )
    reason = "executions_exhausted" if failure else "unsupported_environment"
    inv = replace(
        s.lifecycle.investigation, lifecycle_state=state, diagnostic_outcome=outcome
    )
    event = replace(
        s.lifecycle.history[-1],
        resulting_state=state,
        diagnostic_outcome=outcome,
        reason=reason,
    )
    life = replace(
        s.lifecycle, investigation=inv, history=(*s.lifecycle.history[:-1], event)
    )
    terminal = replace(s, lifecycle=life)
    monkeypatch.setattr(cli, "_run", lambda name: terminal)
    assert cli.main(ARGS) == (1 if failure else 0)
    out, err = capsys.readouterr()
    doc = json.loads(out)
    assert not err
    assert doc["investigation"]["diagnostic_outcome"] == outcome.value
    assert doc["history"]["assessments"][-1]["diagnostic_outcome"] == "supported"
    assert doc["findings"]["mechanism"] == {"status": "supported", "details": None}


def test_mismatched_script_is_internal_error(monkeypatch, capsys):
    from dataclasses import replace

    scenario = cli.build("supported")
    monkeypatch.setattr(
        cli, "build", lambda name: replace(scenario, execution=scenario.execution[1:])
    )
    assert cli.main(ARGS) == 3
    out, err = capsys.readouterr()
    assert not out and "pricing" not in err


@pytest.mark.parametrize("unused", ["reasoning", "execution"])
def test_unexpected_early_completion(monkeypatch, capsys, unused):
    from dataclasses import replace

    # A different failure signature stops reproduction before required work.
    supported = cli.build("supported")
    first = supported.execution[0]
    observation = first.response.observation
    changed = replace(
        observation, result=replace(observation.result, failure_signature="other")
    )
    first = replace(first, response=replace(first.response, observation=changed))
    scenario = replace(
        supported,
        execution=(first, *supported.execution[1:])
        if unused == "execution"
        else (first,),
        reasoning=supported.reasoning if unused == "reasoning" else (),
    )
    monkeypatch.setattr(cli, "build", lambda name: scenario)
    assert cli.main(ARGS) == 3
    out, err = capsys.readouterr()
    assert not out and err == "RootCause could not complete the request.\n"


def test_failure_preserved_with_unused_steps(monkeypatch, capsys):
    from dataclasses import replace

    failed = cli.build("operational-failure")
    scenario = replace(failed, execution=failed.execution * 2)
    monkeypatch.setattr(cli, "build", lambda name: scenario)
    assert cli.main(["investigate", "operational-failure", "--format", "json"]) == 1
    out, err = capsys.readouterr()
    assert not err
    assert json.loads(out)["investigation"]["stopping_reason"] == "executor_unavailable"


@pytest.mark.parametrize(
    "flag,value",
    [
        ("--repository", "../credential-secret"),
        ("--repository", "https://credential-secret"),
        ("--repository-id", "bad/id"),
        ("--base", "HEAD"),
        ("--head", "a" * 64),
        ("--head", "a" * 7),
        ("--test-name", "test_x[param]"),
        ("--test-file", "../test_x.py"),
        ("--implementation", "test_x.py"),
        ("--implementation", "lib.txt"),
        ("extra", "duplicate"),
        ("extra", "overflow"),
    ],
)
def test_invalid_repository_before_registration(flag, value, monkeypatch, capsys):
    args = [
        "investigate-repository",
        "--repository-id",
        "fixture",
        "--repository",
        "/approved",
        "--base",
        "a" * 40,
        "--head",
        "b" * 40,
        "--test-file",
        "test_x.py",
        "--test-name",
        "test_x",
        "--implementation",
        "lib.py",
    ]
    if value == "duplicate":
        args.extend(["--head", "c" * 40])
    elif value == "overflow":
        for i in range(8):
            args.extend(["--implementation", f"lib{i}.py"])
    else:
        args[args.index(flag) + 1] = value
    monkeypatch.setattr(
        cli.repository, "acquire", lambda *a: pytest.fail("unexpected registration")
    )
    assert cli.main(args) == 2
    out, err = capsys.readouterr()
    assert not out and "credential-secret" not in err
