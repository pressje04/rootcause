"""Trusted, invocation-local repository composition. No runtime collection."""

from argparse import Namespace
from collections.abc import Callable
from pathlib import Path
from time import monotonic_ns

from rootcause.adapters.local_git import (
    GitReadLimits,
    LocalGitRepositoryReader,
    LocalRepositoryRegistration,
)
from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application.context import TestTarget
from rootcause.application.fixtures import InvestigationFixture
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.application.repository_context import (
    RepositoryContextRequest,
    SelectionProvider,
    target_id,
)
from rootcause.application.repository_preparation import (
    COMPARISON,
    Failure,
    Prepared,
    Scope,
    prepare,
)
from rootcause.application.snapshots import InvestigationSnapshot
from rootcause.domain import identifiers as ids
from rootcause.domain import repository as r
from rootcause.domain.budget import BudgetLimits, ModelCall
from rootcause.domain.evidence import Evidence, EvidenceKind, SourceRef
from rootcause.domain.experiment import (
    Experiment,
    ExperimentKind,
    ObservedOutcome,
    PredictedOutcome,
)
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.verification import VerificationContext

from .scenarios import _step


def parse(args: Namespace) -> tuple[Scope, Path]:
    args = Namespace(**vars(args))
    for key in (
        "repository_id",
        "repository",
        "base",
        "head",
        "test_file",
        "test_name",
    ):
        values = getattr(args, key)
        if len(values) != 1:
            raise ValueError("duplicate input")
        setattr(args, key, values[0])
    root = Path(args.repository)
    if (
        not root.is_absolute()
        or str(root) != args.repository
        or root.anchor != "/"
        or ".." in root.parts
        or "\0" in args.repository
        or len(args.implementation) > 8
    ):
        raise ValueError("invalid local registration")
    repo = r.RepositoryId(args.repository_id)
    pair = r.RevisionPair(
        r.RepositoryRevision(repo, r.CommitId(args.base)),
        r.RepositoryRevision(repo, r.CommitId(args.head)),
    )
    target = TestTarget(
        r.RepositorySourceRef(pair.head, r.RepositoryPath(args.test_file)),
        args.test_name,
    )
    return Scope(pair, target, tuple(map(r.RepositoryPath, args.implementation))), root


def acquire(
    scope: Scope, root: Path, *, cancelled: Callable[[], bool] = lambda: False
) -> Prepared | Failure:
    def register() -> LocalGitRepositoryReader:
        git = Path("/Library/Developer/CommandLineTools/usr/bin/git")
        if not git.is_file():
            git = Path("/usr/bin/git")
        pair = scope.pair
        registration = LocalRepositoryRegistration(
            pair.head.repository_id,
            root,
            frozenset((pair.base.commit_id, pair.head.commit_id)),
        )
        return LocalGitRepositoryReader(
            [registration], git, GitReadLimits(files=COMPARISON.files)
        )

    return prepare(
        scope, register, StandardLibraryPythonAnalyzer(), cancelled=cancelled
    )


def investigate(
    prepared: Prepared,
    *,
    clock_ns: Callable[[], int] = monotonic_ns,
    cancelled: Callable[[], bool] | None = None,
) -> InvestigationSnapshot:
    context = prepared.context
    owner = InvestigationId("repository-demo")
    run = SyntheticRunRef(context.pair.head.repository_id.value, "scripted", 1)
    ci = Evidence(
        evidence_id=ids.EvidenceId("ci"),
        investigation_id=owner,
        kind=EvidenceKind.CI,
        observation="Synthetic CI failure",
        source_ref=SourceRef(owner, "ci"),
    )
    head = context.pair.head.commit_id.value
    target = target_id(context.target)
    plan = Experiment(
        experiment_id=ids.ExperimentId("repro"),
        investigation_id=owner,
        kind=ExperimentKind.REPRODUCTION,
        revision=head,
        test_target_id=target,
        predicted_outcome=PredictedOutcome.TEST_FAILURE,
    )
    fixture = InvestigationFixture(
        investigation_id=owner,
        run_ref=run,
        initial_evidence=(ci,),
        verification_context=VerificationContext(
            ids.EvidenceRef(owner, ci.evidence_id),
            head,
            None,
            target,
            "synthetic-failure",
            "linux",
            None,
        ),
        limits=BudgetLimits(1, 1, 10000, 10, 50, 10),
        reproduction=plan,
        model_call=ModelCall(30, 8),
        execution_duration_ms=10,
    )
    executor = ScriptedExecutor((_step(plan, 1, ObservedOutcome.PASS),))
    service = InvestigationOrchestrator(
        clock_ns=clock_ns,
        reasoning=ScriptedReasoner(()),
        execution=executor,
        store=InMemoryInvestigationStore(),
        repository_context=SelectionProvider(),
    )
    return service.run(
        fixture,
        repository_request=RepositoryContextRequest(owner, run, context),
        cancelled=cancelled,
    )
