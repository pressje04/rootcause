"""One whole-file analysis per request. Only complete results carry observations."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from typing import Protocol

from rootcause.domain.identifiers import require_type
from rootcause.domain.python_structure import PythonStructure, SymbolKind
from rootcause.domain.repository import SourceContent

from ..contracts import CorrelationError
from .limits import Interrupted, Output, PythonAnalysisLimits, StopReason, extent
from .profile import UnavailableReason as UnavailableReason
from .profile import Unsupported, decode


class PythonAnalysisPolicy(Enum):
    PYTHON_312_V1 = "python-312-v1"


class FailureReason(Enum):
    INVALID_COORDINATES = "invalid_coordinates"
    UNEXPECTED = "unexpected"


@dataclass(frozen=True, slots=True)
class PythonAnalysisRequest:
    source: SourceContent
    limits: PythonAnalysisLimits = PythonAnalysisLimits()
    policy: PythonAnalysisPolicy = PythonAnalysisPolicy.PYTHON_312_V1

    def __post_init__(self) -> None:
        require_type(self.source, SourceContent, "source")
        require_type(self.limits, PythonAnalysisLimits, "limits")
        require_type(self.policy, PythonAnalysisPolicy, "policy")


@dataclass(frozen=True, slots=True)
class _Response:
    request: PythonAnalysisRequest

    def __post_init__(self) -> None:
        require_type(self.request, PythonAnalysisRequest, "request")


@dataclass(frozen=True, slots=True)
class AnalysisComplete(_Response):
    observation: PythonStructure
    nodes: int
    depth: int

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.observation, PythonStructure, "observation")
        try:
            self._validate()
        except Interrupted as error:
            raise ValueError("observation exceeds limits") from error

    def _validate(self) -> None:
        tree = self.observation
        source = self.request.source
        limits = self.request.limits
        lines = extent(source.data, limits)
        if tree.source != source.reference:
            raise ValueError("incompatible source")
        try:
            decode(source.data)
        except Unsupported:
            raise ValueError("unsupported source profile") from None
        if (
            type(self.nodes) is not int
            or type(self.depth) is not int
            or not 1 <= self.depth <= min(self.nodes, limits.depth)
            or self.nodes > limits.nodes
        ):
            raise ValueError("invalid traversal measurements")
        output = Output(limits)
        # Lower bounds only. Unreported syntax can add nodes and depth.
        nodes = depth = 1
        for i, s in enumerate(tree.symbols):
            output.reserve(i, limits.symbols, s.name, s.qualified_name)
            named = s.qualified_name.count(".") + 1
            if named > limits.named_depth:
                raise ValueError("named depth exceeded")
            nodes += 2 + int(
                s.kind is not SymbolKind.CLASS
            )  # declaration, body, arguments
            if s.parent_id:
                nodes -= 1  # may itself be the parent's body
            depth = max(depth, named + 2)
        for i, imp in enumerate(tree.imports):
            output.reserve(i, limits.imports, imp.module, imp.name, imp.alias)
            nodes += 1  # alias
            depth = max(depth, 3)
        if tree.imports and not tree.symbols:
            nodes += 1
        for i, ref in enumerate(tree.references):
            output.reserve(i, limits.references, ref.name)
            length = ref.name.count(".") + 1
            nodes += 2 * length + int(ref.is_call_target)
            depth = max(depth, length + 3 + int(ref.is_call_target))
        if tree.references and not tree.symbols:
            nodes += 1
        if nodes > self.nodes or depth > self.depth:
            raise ValueError("AST limits exceeded")
        for items in (tree.symbols, tree.imports, tree.references):
            for item in items:
                span = item.reference.lines
                if span is None or span.end > lines:
                    raise ValueError("outside source")


@dataclass(frozen=True, slots=True)
class AnalysisUnavailable(_Response):
    reason: UnavailableReason

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.reason, UnavailableReason, "reason")


@dataclass(frozen=True, slots=True)
class AnalysisIncomplete(_Response):
    reason: StopReason

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.reason, StopReason, "reason")


@dataclass(frozen=True, slots=True)
class AnalysisFailure(_Response):
    reason: FailureReason

    def __post_init__(self) -> None:
        _Response.__post_init__(self)
        require_type(self.reason, FailureReason, "reason")


type PythonAnalysisResult = (
    AnalysisComplete | AnalysisUnavailable | AnalysisIncomplete | AnalysisFailure
)


def validate_analysis(
    request: PythonAnalysisRequest, result: PythonAnalysisResult
) -> None:
    require_type(request, PythonAnalysisRequest, "request")
    if (
        not isinstance(
            result,
            AnalysisComplete
            | AnalysisUnavailable
            | AnalysisIncomplete
            | AnalysisFailure,
        )
        or result.request != request
    ):
        raise CorrelationError("unexpected analysis response")


class PythonSourceAnalyzer(Protocol):
    def analyze(
        self, request: PythonAnalysisRequest, *, cancelled: Callable[[], bool] = ...
    ) -> PythonAnalysisResult: ...
