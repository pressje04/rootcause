"""FR-011/V-FR-011, FR-012/V-FR-012, NFR-008/V-NFR-008 (domain)."""

from dataclasses import replace

import pytest

from rootcause.domain import verification as v
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.investigation import DiagnosticOutcome as D
from rootcause.domain.investigation import FindingStatus as F

N, S, C, INC = F.NOT_EVALUATED, F.SUPPORTED, F.CONTRADICTED, F.INCONCLUSIVE
U, A, B = D.INCONCLUSIVE, D.PARTIAL, D.SUPPORTED


@pytest.mark.parametrize(
    "left,right,expected",
    [
        (N, N, U),
        (N, S, A),
        (N, C, U),
        (N, INC, U),
        (S, N, A),
        (S, S, B),
        (S, C, A),
        (S, INC, A),
        (C, N, U),
        (C, S, A),
        (C, C, U),
        (C, INC, U),
        (INC, N, U),
        (INC, S, A),
        (INC, C, U),
        (INC, INC, U),
    ],
)
def test_diagnostic_matrix(left, right, expected):
    assert v.aggregate(left, right) is expected


def test_cannot_reconstruct_unsupported_finding_as_supported():
    with pytest.raises(ValueError):
        replace(v.remediation(), status=S)


M, X, R = v.Comparison.MATCHED, v.Comparison.CONTRADICTED, v.Comparison.UNRESOLVED


@pytest.mark.parametrize(
    "prediction,actual,signature,expected",
    [
        (P.PASS, O.PASS, None, M),
        (P.TEST_FAILURE, O.PASS, None, X),
        (P.PASS, O.TEST_FAILURE, "target", X),
        (P.TEST_FAILURE, O.TEST_FAILURE, "target", M),
        (P.PASS, O.TEST_FAILURE, "other", R),
        (P.TEST_FAILURE, O.TEST_FAILURE, "other", R),
        (P.TEST_FAILURE, O.TEST_FAILURE, None, R),
    ],
)
def test_signature_sensitive_prediction(prediction, actual, signature, expected):
    assert v.compare(prediction, actual, signature, "target") is expected


@pytest.mark.parametrize("prediction", list(P))
@pytest.mark.parametrize(
    "actual", [O.TIMEOUT, O.SETUP_ERROR, O.CANCELLED, O.UNRESOLVED, None]
)
def test_execution_problems_are_not_counterevidence(prediction, actual):
    assert v.compare(prediction, actual, None, "target") is R
