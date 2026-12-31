"""Trusted synthetic inputs. Only sanitized, reasoning-visible facts belong in
initial_evidence. Probe authorization is independent of semantic expectations.
"""

from dataclasses import dataclass

from rootcause.domain.budget import BudgetLimits, ModelCall, require_count
from rootcause.domain.evidence import Evidence, EvidenceKind
from rootcause.domain.experiment import Experiment
from rootcause.domain.experiment import ExperimentKind as K
from rootcause.domain.experiment import ObservedOutcome as O
from rootcause.domain.experiment import PredictedOutcome as P
from rootcause.domain.identifiers import require_text, require_type
from rootcause.domain.investigation import InvestigationId, SyntheticRunRef
from rootcause.domain.records import InvestigationRecords
from rootcause.domain.verification import Expectation, VerificationContext


@dataclass(frozen=True, slots=True)
class PermittedProbe:
    revision: str
    test_target_id: str
    intervention_fingerprint: str

    def __post_init__(self) -> None:
        for field in (
            self.revision,
            self.test_target_id,
            self.intervention_fingerprint,
        ):
            require_text(field, "probe identifier")

    def matches(self, plan: Experiment) -> bool:
        return (plan.revision, plan.test_target_id, plan.intervention_fingerprint) == (
            self.revision,
            self.test_target_id,
            self.intervention_fingerprint,
        )


@dataclass(frozen=True, slots=True)
class RetryPolicy:
    """Fixture-wide transient classification for each plan. Unknown completion
    additionally requires that all fixture actions are safe to repeat."""

    max_retries: int = 0
    transient: tuple[O, ...] = ()
    safe_repeat_unknown: bool = False

    def __post_init__(self) -> None:
        require_count(self.max_retries)
        require_type(self.transient, tuple, "transient outcomes")
        require_type(self.safe_repeat_unknown, bool, "safe repeat")
        for outcome in self.transient:
            if outcome not in (O.TIMEOUT, O.SETUP_ERROR, O.UNRESOLVED):
                raise ValueError("invalid transient outcome")


@dataclass(frozen=True, slots=True, kw_only=True)
class InvestigationFixture:
    investigation_id: InvestigationId
    run_ref: SyntheticRunRef
    initial_evidence: tuple[Evidence, ...]
    verification_context: VerificationContext
    limits: BudgetLimits
    reproduction: Experiment
    model_call: ModelCall
    execution_duration_ms: int
    baseline: Experiment | None = None
    localization_plans: tuple[Experiment, ...] = ()
    permitted_probes: tuple[PermittedProbe, ...] = ()
    expectations: tuple[Expectation, ...] = ()
    retry_policy: RetryPolicy = RetryPolicy()
    supported_environments: tuple[str, ...] | None = None

    def __post_init__(self) -> None:
        require_type(self.run_ref, SyntheticRunRef, "run")
        require_type(self.limits, BudgetLimits, "limits")
        require_type(self.model_call, ModelCall, "model call")
        require_count(self.execution_duration_ms, 1)
        require_type(self.retry_policy, RetryPolicy, "retry policy")
        ctx = self.verification_context
        require_type(ctx, VerificationContext, "context")
        if ctx.executions or ctx.declarations:
            raise ValueError("prepopulated execution history")
        if self.supported_environments is not None:
            require_type(self.supported_environments, tuple, "environments")
            for environment in self.supported_environments:
                require_text(environment, "environment")
        records = InvestigationRecords(
            self.investigation_id, evidence=self.initial_evidence
        )
        if any(e.kind is EvidenceKind.REPOSITORY_STATIC for e in self.initial_evidence):
            raise ValueError("repository evidence requires collection")
        if not any(
            e.kind is EvidenceKind.CI
            and e.evidence_id == ctx.ci.evidence_id
            and e.investigation_id == ctx.ci.investigation_id
            for e in self.initial_evidence
        ):
            raise ValueError("invalid fixture CI evidence")
        self._plans(records)
        require_type(self.permitted_probes, tuple, "permitted probes")
        for probe in self.permitted_probes:
            require_type(probe, PermittedProbe, "probe")
            if (
                probe.revision != ctx.head
                or probe.test_target_id != ctx.target
                or probe.intervention_fingerprint == ctx.intervention
            ):
                raise ValueError("probe outside scope or duplicates localization")
        if len(set(self.permitted_probes)) != len(self.permitted_probes):
            raise ValueError("duplicate probe")
        require_type(self.expectations, tuple, "expectations")
        seen = set()
        for rule in self.expectations:
            require_type(rule, Expectation, "expectation")
            key = (rule.candidate.hypothesis_id, rule.intervention, rule.expected)
            if (
                key in seen
                or rule.candidate.investigation_id != self.investigation_id
                or rule.source.kind is not EvidenceKind.SOURCE
                or rule.source not in self.initial_evidence
                or (
                    rule.intent is not None
                    and (
                        rule.intent.kind is not EvidenceKind.SOURCE
                        or rule.intent not in self.initial_evidence
                    )
                )
                or not any(
                    p.intervention_fingerprint == rule.intervention
                    for p in self.permitted_probes
                )
            ):
                raise ValueError("ambiguous or unrelated expectation")
            seen.add(key)

    def _plans(self, records: InvestigationRecords) -> None:
        ctx = self.verification_context
        require_type(self.localization_plans, tuple, "localization plans")
        if (ctx.baseline is None) != (
            self.baseline is None
        ) or ctx.baseline == ctx.head:
            raise ValueError("inconsistent baseline")
        if self.localization_plans and (not self.baseline or not ctx.intervention):
            raise ValueError("controlled change needs baseline and intervention")
        plans: list[tuple[Experiment, K, str | None, P, str | None]] = [
            (self.reproduction, K.REPRODUCTION, ctx.head, P.TEST_FAILURE, None)
        ]
        if self.baseline is not None:
            require_type(self.baseline, Experiment, "baseline")
            plans.append((self.baseline, K.BASELINE, ctx.baseline, P.PASS, None))
        revisions = set()
        for plan in self.localization_plans:
            require_type(plan, Experiment, "localization")
            if plan.revision in revisions or plan.revision not in (
                ctx.head,
                ctx.baseline,
            ):
                raise ValueError("invalid localization revision")
            revisions.add(plan.revision)
            plans.append(
                (
                    plan,
                    K.LOCALIZATION,
                    plan.revision,
                    P.PASS if plan.revision == ctx.head else P.TEST_FAILURE,
                    ctx.intervention,
                )
            )
        for item, kind, revision, prediction, change in plans:
            records = records.add_experiment(item)
            if (
                item.kind,
                item.revision,
                item.test_target_id,
                item.predicted_outcome,
                item.intervention_fingerprint,
            ) != (kind, revision, ctx.target, prediction, change):
                raise ValueError("inconsistent deterministic experiment")
