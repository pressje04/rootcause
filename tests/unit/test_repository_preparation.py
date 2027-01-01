"""FR-005/V-FR-005. No acquisition beyond the preparation window."""

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import context as c
from rootcause.domain import repository as r


def scope():
    from rootcause.application.repository_preparation import Scope

    head = r.RepositoryRevision(r.RepositoryId("test"), r.CommitId("a" * 40))
    return Scope(
        r.RevisionPair(head, head),
        c.TestTarget(
            r.RepositorySourceRef(head, r.RepositoryPath("test_x.py")), "test_x"
        ),
        (),
    )


@pytest.mark.parametrize("cancelled", [False, True])
def test_registration_window(cancelled):
    from rootcause.application.repository_preparation import prepare

    now = 0

    def register():
        nonlocal now
        now = 30
        return object()

    result = prepare(
        scope(),
        register,
        StandardLibraryPythonAnalyzer(),
        clock=lambda: now,
        cancelled=lambda: cancelled and now >= 30,
    )
    assert result.reason == ("cancelled" if cancelled else "deadline")
    assert result.summary.elapsed_ms == 30000


def test_pre_cancel_does_not_register():
    from rootcause.application.repository_preparation import prepare

    result = prepare(
        scope(),
        lambda: pytest.fail("registered after cancellation"),
        StandardLibraryPythonAnalyzer(),
        cancelled=lambda: True,
    )
    assert result.reason == "cancelled" and result.summary.analysis_attempts == 0


def test_deadline_overrun_remains_reportable():
    from rootcause.application.repository_preparation import SECONDS, Failure, prepare
    from rootcause.reporting.repository import failure_document

    now = 0

    def register():
        nonlocal now
        now = SECONDS + 0.0005
        return object()

    outcome = prepare(
        scope(), register, StandardLibraryPythonAnalyzer(), clock=lambda: now
    )
    assert isinstance(outcome, Failure)
    doc = failure_document(outcome)
    assert doc["reason"] == "deadline"
    assert doc["preparation"]["elapsed_ms"] == SECONDS * 1000 + 1
