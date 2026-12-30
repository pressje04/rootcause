"""Synchronous, cooperative analysis of committed bytes only."""

import ast
import warnings
from collections.abc import Callable
from time import monotonic

from rootcause.application import python_analysis as a
from rootcause.application import test_discovery as api
from rootcause.application.python_analysis.limits import Budget, Interrupted, extent
from rootcause.application.python_analysis.profile import Unsupported, decode
from rootcause.domain.identifiers import require_type

from .extraction import Extraction
from .observations import Observations
from .source import CoordinatesError, decorators


class StandardLibraryPythonAnalyzer:
    def __init__(self, clock: Callable[[], float] = monotonic):
        self.clock = clock

    def analyze(
        self,
        request: a.PythonAnalysisRequest,
        *,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> a.PythonAnalysisResult:
        result = self._run(request, cancelled, None)
        assert not isinstance(result, api.Discovered)
        return result

    def analyze_tests(
        self,
        request: api.DiscoveryRequest,
        *,
        cancelled: Callable[[], bool] = lambda: False,
    ) -> api.DiscoveryResult:
        require_type(request, api.DiscoveryRequest, "request")
        result = self._run(request.python, cancelled, Observations(request))
        if isinstance(result, api.Discovered):
            return result
        assert not isinstance(result, a.AnalysisComplete)
        return api.DiscoveryStopped(request, result)

    def _run(
        self,
        request: a.PythonAnalysisRequest,
        cancelled: Callable[[], bool],
        extra: Observations | None,
    ) -> a.PythonAnalysisResult | api.Discovered:
        require_type(request, a.PythonAnalysisRequest, "request")
        try:
            budget = Budget(request.limits, cancelled, self.clock)
            budget.check()
            source = request.source
            lines = extent(source.data, request.limits)
            text = decode(source.data)
            budget.check()
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", SyntaxWarning)
                    tree = ast.parse(
                        text,
                        filename="<rootcause-source>",
                        mode="exec",
                        feature_version=(3, 12),
                    )
            except SyntaxError:
                budget.check()
                return a.AnalysisUnavailable(request, a.UnavailableReason.SYNTAX)
            budget.check()
            extraction = Extraction(
                source.reference, lines, decorators(text, budget), budget
            )
            observation = extraction.traverse(tree, extra)
            budget.check()
            result = a.AnalysisComplete(
                request, observation, budget.nodes, budget.depth
            )
            budget.check()
            if extra is not None:
                contexts = extra.ordered(extraction)
                budget.check()
                uses = tuple(
                    context.use(
                        observation.references[context.ordinal - 1]
                        if context.ordinal is not None
                        else None
                    )
                    for context in contexts
                )
                discovered = api.Discovered(
                    extra.request,
                    result,
                    tuple(extra.assertions),
                    contexts,
                    uses,
                    tuple(extra.bindings),
                    extra.uncertain(extraction),
                )
                budget.check()
                return discovered
            return result
        except Unsupported as error:
            return a.AnalysisUnavailable(request, error.reason)
        except Interrupted as error:
            return a.AnalysisIncomplete(request, error.reason)
        except (MemoryError, RecursionError):
            return a.AnalysisIncomplete(request, a.StopReason.RESOURCE)
        except CoordinatesError:
            return a.AnalysisFailure(request, a.FailureReason.INVALID_COORDINATES)
        except Exception:
            return a.AnalysisFailure(request, a.FailureReason.UNEXPECTED)
