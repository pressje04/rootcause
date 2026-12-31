"""FR-005/V-FR-005, FR-012/V-FR-012 and NFR-008/V-NFR-008. Scripted M1 work."""

from dataclasses import replace

import pytest

from rootcause.adapters.memory import InMemoryInvestigationStore
from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.adapters.scripted import ScriptedExecutor, ScriptedReasoner
from rootcause.application import context as c
from rootcause.application import python_analysis as py
from rootcause.application import reasoning as reasoning
from rootcause.application import repository_context as rc
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.application.orchestrator import InvestigationOrchestrator
from rootcause.domain import repository as r
from rootcause.domain.evidence import EvidenceKind
from rootcause.domain.investigation import FindingStatus as F
from rootcause.domain.investigation import InvestigationPhase as Phase
from rootcause.domain.investigation import LifecycleState as State

from . import test_investigation_workflow as m
from .test_local_git import commit, reader
from .test_local_git import repo as repo
from .test_revision_comparison import compare


def binding(context=None):
    if context is None:
        head = r.RepositoryRevision(r.RepositoryId("repo"), r.CommitId("a" * 40))
        pair = r.RevisionPair(replace(head, commit_id=r.CommitId("b" * 40)), head)
        source = r.SourceContent(
            r.RepositorySourceRef(head, r.RepositoryPath("test_f.py")),
            b"def test_f(): assert 42",
        )
        d = StandardLibraryPythonAnalyzer().analyze_tests(
            td.DiscoveryRequest(py.PythonAnalysisRequest(source))
        )
        context = c.ContextRequest(
            pair, c.TestTarget(source.reference, "test_f"), discovery=(d.request, d)
        )
    pair = context.pair
    run = replace(m.FIX.run_ref, repository_id=pair.head.repository_id.value)
    req = rc.RepositoryContextRequest(m.OWNER, run, context)
    ctx = replace(
        m.CTX,
        head=pair.head.commit_id.value,
        baseline=pair.base.commit_id.value,
        target=rc.target_id(context.target),
    )

    def pin(plan):
        return replace(
            plan,
            revision=ctx.head if plan.revision == "head" else ctx.baseline,
            test_target_id=ctx.target,
        )

    fix = replace(
        m.FIX,
        run_ref=run,
        verification_context=ctx,
        reproduction=pin(m.REPRO),
        baseline=pin(m.BASE),
        localization_plans=(pin(m.REVERT),),
        permitted_probes=(
            replace(
                m.FIX.permitted_probes[0], revision=ctx.head, test_target_id=ctx.target
            ),
        ),
    )
    return fix, req


def step(plan, seq, outcome):
    old = m.step(plan, seq, outcome)
    target = plan.test_target_id
    obs = old.response.observation
    return replace(
        old,
        expected=replace(old.expected, test_target_id=target),
        response=replace(
            old.response,
            observation=replace(obs, identity=replace(obs.identity, target=target)),
        ),
    )


PROVIDER = rc.SelectionProvider()


def service(*steps, provider=PROVIDER, clock=lambda: 0, store=None, reasoner=None):
    return InvestigationOrchestrator(
        reasoning=reasoner or ScriptedReasoner(()),
        execution=ScriptedExecutor(steps),
        store=store or InMemoryInvestigationStore(),
        repository_context=provider,
        clock_ns=clock,
    )


def test_admit_once_and_nonreproduction():
    fixture, req = binding()
    store = m.RecordingStore()
    result = service(step(fixture.reproduction, 1, m.O.PASS), store=store).run(
        fixture, repository_request=req
    )
    view = result.repository_context
    assert view is not None and len(view.evidence) == 2
    assert all(e.kind is EvidenceKind.REPOSITORY_STATIC for e in view.evidence)
    assert result.admission.records.evidence[3:5] == view.evidence
    assert (
        result.admission.usage.executions == 1
        and result.admission.usage.model_calls == 0
    )
    inv = result.lifecycle.investigation
    assert inv.localization_status is F.INCONCLUSIVE
    assert inv.mechanism_status is F.NOT_EVALUATED
    assert inv.remediation_status is F.NOT_EVALUATED
    first = next(i for i, s in enumerate(store.history) if s.repository_context)
    assert store.history[first].lifecycle.investigation.phase is Phase.COLLECTING
    assert all(s.repository_context is view for s in store.history[first:])
    with pytest.raises(ValueError):
        replace(fixture, initial_evidence=(*fixture.initial_evidence, *view.evidence))
    with pytest.raises(ValueError):
        replace(result, repository_context=None)
    with pytest.raises(ValueError):
        replace(
            result,
            admission=replace(
                result.admission,
                records=replace(
                    result.admission.records,
                    evidence=fixture.initial_evidence
                    + result.admission.records.evidence[5:],
                ),
            ),
        )


def test_binding_rejected_before_work():
    fixture, req = binding()
    for other in (
        replace(req, investigation_id=replace(m.OWNER, value="another")),
        replace(req, run_ref=replace(req.run_ref, attempt=2)),
        replace(
            req,
            context=replace(
                req.context,
                target=replace(req.context.target, qualified_name="test_other"),
            ),
        ),
        replace(
            req,
            context=replace(
                req.context,
                pair=replace(
                    req.context.pair,
                    base=replace(req.context.pair.base, commit_id=r.CommitId("c" * 40)),
                ),
            ),
        ),
    ):
        runner = service()
        with pytest.raises(CorrelationError):
            runner.run(fixture, repository_request=other)
        assert runner.store.load(m.OWNER) is None
    with pytest.raises(ValueError):
        service(provider=None).run(fixture, repository_request=req)


@pytest.mark.parametrize("duration", [100, 101])
def test_late_collection(duration):
    fixture, req = binding()
    now = 0

    class Late(rc.SelectionProvider):
        def collect(self, *args, **kwargs):
            nonlocal now
            result = super().collect(*args, **kwargs)
            now = duration * 1_000_000
            return result

    runner = service(provider=Late(), clock=lambda: now)
    result = runner.run(fixture, repository_request=req)
    assert result.admission.elapsed_ms == duration and not result.admission.history
    assert result.lifecycle.history[-1].reason == "deadline"
    assert not runner.execution.history and not runner.reasoning.history
    assert not result.repository_context.evidence


@pytest.mark.parametrize("cancel", [False, True])
def test_provider_failure_and_cancellation(cancel):
    fixture, req = binding()
    now = 0

    class Broken:
        def collect(self, *args, **kwargs):
            nonlocal now
            now = 3_000_001
            raise RuntimeError("sensitive provider failure")

    result = service(provider=Broken(), clock=lambda: now).run(
        fixture, repository_request=req, cancelled=lambda: cancel and now > 0
    )
    assert result.lifecycle.investigation.lifecycle_state is (
        State.CANCELLED if cancel else State.FAILED
    )
    assert result.admission.elapsed_ms == 4 and result.admission.history == ()
    assert "sensitive" not in repr(result)


def test_pinned_pipeline_and_independent_support(repo):
    p, _, _ = repo
    (p / "lib.py").write_bytes(b"def f(): return 1")
    base = commit(p)
    (p / "lib.py").write_bytes(b"def f(): return 2")
    (p / "test_f.py").write_bytes(
        b"from lib import f\ndef test_f(): assert f() == 'private-literal'\nraise RuntimeError()"
    )
    head = commit(p)
    rd = reader(p, base, head)
    compared = compare(rd, base, head)
    lib, test = (
        rd.read_inventory_source(x.new.reference, x.new.content_id, 1024)
        for x in compared.observation.changes
    )
    analyzer = StandardLibraryPythonAnalyzer()
    tests = analyzer.analyze_tests(
        td.DiscoveryRequest(py.PythonAnalysisRequest(test.source))
    )
    scope = td.MatchingRequest(
        tests, (analyzer.analyze(py.PythonAnalysisRequest(lib.source)),)
    )
    prepared = c.ContextRequest(
        compared.request.pair,
        c.TestTarget(test.source.reference, "test_f"),
        (compared.request, compared),
        (tests.request, tests),
        (scope, td.match(scope)),
        (lib, test),
    )
    fixture, req = binding(prepared)
    candidate = replace(
        m.H, evidence_refs=(*m.H.evidence_refs, m.link("repository-static-v1-0003"))
    )
    fixture = replace(fixture, expectations=(replace(m.RULE, candidate=candidate),))
    plan = replace(
        m.PROBE,
        revision=fixture.verification_context.head,
        test_target_id=fixture.verification_context.target,
    )
    calls = []

    class Script:
        def reason(self, request):
            calls.append(request)
            proposal = (
                reasoning.HypothesisProposal(candidate)
                if request.sequence == 4
                else reasoning.ExperimentProposal(plan)
            )
            return reasoning.ReasoningResponse(
                m.OWNER, request.sequence, proposal, m.TokenUsage(20, 3), 1
            )

    def investigate():
        runner = service(
            step(fixture.reproduction, 1, m.O.TEST_FAILURE),
            step(fixture.baseline, 2, m.O.PASS),
            step(fixture.localization_plans[0], 3, m.O.PASS),
            step(plan, 6, m.O.PASS),
            reasoner=Script(),
        )
        return runner.run(fixture, repository_request=req)

    result = investigate()
    view = result.repository_context
    assert [i.tier for i in view.selection.items] == [1, 2, 3, 6, 6]
    assert view.changes[0].old.revision == prepared.pair.base
    assert view.changes[0].new.revision == prepared.pair.head
    assert view.changes[0].edits[0].new == view.selection.items[2].reference
    assert view.assertions[0].equality_operand == 1
    assert (
        view.relationships[0].candidates[0].identity == view.selection.items[2].symbol
    )
    assert result.admission.records.hypotheses == (candidate,)
    verified = result.verification_context
    assert len(verified.executions) == 4
    (declaration,) = verified.declarations
    assert declaration.ticket is result.admission.history[-1].reservation
    assert (
        replace(verified, executions=(), declarations=())
        == fixture.verification_context
    )
    assert len(calls) == 2
    for call in calls:
        assert call.repository_context is view
        assert (
            call.records.get_evidence(candidate.evidence_refs[-1]) is view.evidence[2]
        )
        assert "private-literal" not in repr(call)
        with pytest.raises(ValueError):
            replace(call, repository_context=None)
    inv = result.lifecycle.investigation
    assert inv.mechanism_status is inv.localization_status is F.SUPPORTED
    assert inv.remediation_status is F.NOT_EVALUATED
    assert result.admission.elapsed_ms == 10
    assert result == investigate()


def test_publication_failure_accounts_time_without_partial_batch():
    fixture, req = binding()
    now = 0

    class Measured(rc.SelectionProvider):
        def collect(self, *args, **kwargs):
            nonlocal now
            now = 2_000_000
            return super().collect(*args, **kwargs)

    class Rejecting(InMemoryInvestigationStore):
        def save(self, snapshot):
            if snapshot.repository_context is not None:
                raise RuntimeError("rejected")
            super().save(snapshot)

    runner = service(provider=Measured(), store=Rejecting(), clock=lambda: now)
    with pytest.raises(RuntimeError, match="rejected"):
        runner.run(fixture, repository_request=req)
    stored = runner.store.load(m.OWNER)
    assert stored.lifecycle.investigation.lifecycle_state is State.FAILED
    assert (
        stored.admission.elapsed_ms == 2
        and stored.admission.records.evidence == fixture.initial_evidence
    )
    assert stored.repository_context is None and not runner.execution.history


def test_translation_exhaustion_and_missing_context():
    fixture, req = binding()
    for limits, expected in (
        (c.ContextLimits(text_bytes=150), rc.CollectionStop.PROJECTION_LIMIT),
        (c.ContextLimits(work=1), c.StopReason.RESOURCE),
    ):
        reduced = replace(req, context=replace(req.context, limits=limits))
        result = service(step(fixture.reproduction, 1, m.O.PASS)).run(
            fixture, repository_request=reduced
        )
        assert result.repository_context.stop is expected
        assert not result.repository_context.evidence
        assert result.admission.usage.executions == 1
    empty = replace(req, context=replace(req.context, discovery=None))
    result = service(step(fixture.reproduction, 1, m.O.PASS)).run(
        fixture, repository_request=empty
    )
    assert (
        result.repository_context.selection.target.status is c.TargetStatus.NOT_SUPPLIED
    )
    assert not result.repository_context.evidence


def test_corrupt_response_and_identifier_collision():
    fixture, req = binding()

    class Unrelated(rc.SelectionProvider):
        def collect(self, request, **kwargs):
            return super().collect(
                replace(request, run_ref=replace(request.run_ref, attempt=99)), **kwargs
            )

    runner = service(provider=Unrelated())
    result = runner.run(fixture, repository_request=req)
    assert result.lifecycle.investigation.lifecycle_state is State.FAILED
    assert (
        not runner.execution.history
        and result.repository_context.stop is rc.CollectionStop.FAILED
    )
    collision = m.fact("repository-static-v1-0001", "existing")
    with pytest.raises(CorrelationError):
        service().run(
            replace(fixture, initial_evidence=(*fixture.initial_evidence, collision)),
            repository_request=req,
        )


@pytest.mark.parametrize("cancel", [False, True])
def test_cancelled_during_projection_and_local_deadline(cancel):
    fixture, req = binding()
    projecting = False
    ticks = 0

    class Provider(rc.SelectionProvider):
        def collect(self, *args, **kwargs):
            nonlocal projecting
            result = super().collect(*args, **kwargs)
            projecting = True
            return result

    def clock():
        nonlocal ticks
        if projecting:
            ticks += 1
        return 2_000_000 if ticks > 6 else 0

    request = replace(
        req,
        context=replace(
            req.context, limits=c.ContextLimits(seconds=0.001 if not cancel else 1)
        ),
    )
    runner = service(
        step(fixture.reproduction, 1, m.O.PASS), provider=Provider(), clock=clock
    )
    result = runner.run(
        fixture, repository_request=request, cancelled=lambda: cancel and ticks > 6
    )
    assert not result.repository_context.evidence
    if cancel:
        assert result.lifecycle.investigation.lifecycle_state is State.CANCELLED
        assert result.admission.elapsed_ms == 2 and not runner.execution.history
    else:
        assert result.repository_context.stop is rc.CollectionStop.DEADLINE
        assert (
            result.admission.elapsed_ms == 4 and result.admission.usage.executions == 1
        )


def test_deadline_crossed_while_publishing():
    fixture, req = binding()
    now = 0

    class Slow(InMemoryInvestigationStore):
        def save(self, snapshot):
            nonlocal now
            super().save(snapshot)
            if snapshot.repository_context:
                now = 100_000_000

    runner = service(store=Slow(), clock=lambda: now)
    result = runner.run(fixture, repository_request=req)
    assert result.lifecycle.history[-1].reason == "deadline"
    assert result.admission.elapsed_ms == 100 and not runner.execution.history


def test_checkpoint_rejects_context_substitution_or_removal():
    fixture, req = binding()
    store = InMemoryInvestigationStore()
    result = service(step(fixture.reproduction, 1, m.O.PASS), store=store).run(
        fixture, repository_request=req
    )
    another = service(step(fixture.reproduction, 1, m.O.PASS)).run(
        fixture, repository_request=req
    )
    with pytest.raises(ValueError):
        replace(result, repository_context=another.repository_context)
    with pytest.raises(ValueError):
        store.save(another)
    records = result.admission.records
    altered = tuple(
        replace(e, observation="changed")
        if e.kind is EvidenceKind.REPOSITORY_STATIC
        else e
        for e in records.evidence
    )
    with pytest.raises(ValueError):
        replace(
            result,
            admission=replace(
                result.admission, records=replace(records, evidence=altered)
            ),
        )
    stripped = replace(
        records,
        evidence=tuple(
            e for e in records.evidence if e.kind is not EvidenceKind.REPOSITORY_STATIC
        ),
    )
    # A standalone synthetic snapshot cannot prove what used to be present.
    detached = replace(
        result,
        admission=replace(result.admission, records=stripped),
        repository_context=None,
    )
    with pytest.raises(ValueError):
        store.save(detached)
    assert store.load(m.OWNER) is result


def test_early_cancel_does_not_contact_provider():
    fixture, req = binding()

    class Unreachable:
        def collect(self, *args, **kwargs):
            pytest.fail("collection dispatched")

    runner = service(provider=Unreachable())
    result = runner.run(fixture, repository_request=req, cancelled=lambda: True)
    assert result.lifecycle.investigation.lifecycle_state is State.CANCELLED
    assert result.repository_context is None
    assert result.admission.elapsed_ms == 0 and not result.admission.history


def test_collection_cannot_backfill_hypothesis_references():
    fixture, req = binding()
    history = m.RecordingStore()
    service(step(fixture.reproduction, 1, m.O.PASS), store=history).run(
        fixture, repository_request=req
    )
    store = InMemoryInvestigationStore()
    queued, collecting, attached = history.history[:3]
    store.save(queued)
    store.save(collecting)
    linked = replace(m.H, evidence_refs=(m.link("repository-static-v1-0001"),))
    records = attached.admission.records.add_hypothesis(linked)
    with pytest.raises(ValueError):
        store.save(
            replace(attached, admission=replace(attached.admission, records=records))
        )
    assert store.load(m.OWNER) is collecting


@pytest.mark.parametrize(
    "mutation",
    [
        {"signature": "other-failure"},
        {"environment": "other-environment"},
        {"ci": m.link("other-ci")},
        {"baseline": None},
        {"baseline": "b" * 40},
        {"intervention": "other-change"},
        {"intervention": None},
    ],
    ids=[
        "signature",
        "environment",
        "ci",
        "drop-baseline",
        "add-baseline",
        "change-intervention",
        "drop-intervention",
    ],
)
def test_attached_checkpoint_preserves_verification_scope(mutation):
    fixture, req = binding()
    if mutation.get("baseline") is not None:
        # A pinned comparison base need not be an authorized execution baseline.
        fixture = replace(
            fixture,
            verification_context=replace(fixture.verification_context, baseline=None),
            baseline=None,
            localization_plans=(),
        )
    alternate = m.fact("other-ci", "other observation", EvidenceKind.CI)
    fixture = replace(fixture, initial_evidence=(*fixture.initial_evidence, alternate))
    history = m.RecordingStore()
    service(step(fixture.reproduction, 1, m.O.PASS), store=history).run(
        fixture, repository_request=req
    )
    store = InMemoryInvestigationStore()
    for snapshot in history.history:
        store.save(snapshot)
        if snapshot.repository_context is not None:
            break
    attached = store.load(m.OWNER)
    assert attached.repository_context is not None
    changed = replace(attached.verification_context, **mutation)
    assert changed != attached.verification_context
    # Each replacement is valid in isolation. Only the prior checkpoint
    # establishes which scope was authorized at collection.
    candidate = replace(attached, verification_context=changed)
    assert candidate.repository_context is attached.repository_context
    with pytest.raises(ValueError, match="verification scope"):
        store.save(candidate)
    assert store.load(m.OWNER) is attached
