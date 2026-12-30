"""Opt-in test facts collected during the existing occurrence traversal."""

import ast
import math
from dataclasses import replace
from typing import TYPE_CHECKING

from rootcause.application import test_discovery as api
from rootcause.application.python_analysis.limits import StopReason, admit
from rootcause.application.test_discovery.discovery import (
    conventional,
    eligible,
    marked,
)
from rootcause.application.test_discovery.limits import Retained
from rootcause.domain import test_structure as d
from rootcause.domain.python_structure import (
    PythonReference,
    PythonSymbol,
    SymbolId,
    SymbolKind,
)

if TYPE_CHECKING:
    from .extraction import Extraction, _Frame

_DECL = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_DEFER = (
    ast.Lambda,
    ast.GeneratorExp,
    ast.ListComp,
    ast.DictComp,
    ast.SetComp,
    ast.TypeAlias,
)
_OPS = {
    ast.Eq: d.Operator.EQ,
    ast.NotEq: d.Operator.NE,
    ast.Is: d.Operator.IS,
    ast.IsNot: d.Operator.IS_NOT,
    ast.Lt: d.Operator.LT,
    ast.LtE: d.Operator.LE,
    ast.Gt: d.Operator.GT,
    ast.GtE: d.Operator.GE,
    ast.In: d.Operator.IN,
    ast.NotIn: d.Operator.NOT_IN,
}
_TYPES = {
    bool: d.LiteralKind.BOOL,
    int: d.LiteralKind.INT,
    float: d.LiteralKind.FLOAT,
    str: d.LiteralKind.STRING,
    bytes: d.LiteralKind.BYTES,
    type(None): d.LiteralKind.NONE,
}


class Observations:
    def __init__(self, request: api.DiscoveryRequest):
        self.request = request
        self.enabled = conventional(request.python.source.reference.path)
        self.cost = Retained(request.limits)
        self.qualifications: set[SymbolId | None] = set()
        self.tests: set[SymbolId] = set()
        self.assertions: list[d.Assertion] = []
        self.bindings: list[d.Binding] = []
        self.pending: list[tuple[int, int, d.ReferenceContext]] = []
        self.counts: dict[SymbolId, int] = {}

    def literal(self, ex: "Extraction", node: ast.expr) -> d.Literal | None:
        ex.budget.check()
        sign = ""
        original = node
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd | ast.USub):
            sign = "+" if isinstance(node.op, ast.UAdd) else "-"
            node = node.operand
        if not isinstance(node, ast.Constant):
            return None
        value = node.value
        kind = _TYPES.get(type(value))
        if (
            kind is None
            or (sign and type(value) not in (int, float))
            or (type(value) is float and not math.isfinite(value))
        ):
            return None
        if not isinstance(value, str | bytes | int | float | None):
            return None
        if isinstance(value, str | bytes):
            admit(len(value) <= self.cost.limits.literal)
        result = d.Literal(kind, value, ex.location(original), sign)
        self.cost.literal(result)
        return result

    def assertion(self, ex: "Extraction", test: SymbolId, node: ast.Assert) -> None:
        self.cost.record(len(self.assertions), self.cost.limits.assertions)
        index = self.counts.get(test, 0) + 1
        self.counts[test] = index
        expr = node.test
        operators: tuple[d.Operator, ...]
        operands: tuple[d.Literal | None, ...]
        if isinstance(expr, ast.Compare):
            # Each comparator requires at least an operator and an operand.
            admit(
                2 * len(expr.ops) <= ex.budget.limits.nodes - ex.budget.nodes,
                StopReason.NODES,
            )
            operators = tuple(_OPS[type(op)] for op in expr.ops)
            operands = (self.literal(ex, expr.left),) + tuple(
                self.literal(ex, x) for x in expr.comparators
            )
        else:
            op = (
                d.Operator.COMPOUND
                if isinstance(expr, ast.BoolOp)
                else d.Operator.TRUTH
            )
            if isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
                op = d.Operator.NEGATED
                expr = expr.operand
            operators = (op,)
            operands = (self.literal(ex, expr),)
        self.assertions.append(
            d.Assertion(test, index, ex.location(node), operators, operands)
        )

    def bind(self, item: d.Binding) -> None:
        self.cost.record(len(self.bindings), self.cost.limits.bindings)
        self.cost.binding(item)
        self.bindings.append(item)

    def visit(
        self,
        ex: "Extraction",
        stack: list["_Frame"],
        node: ast.AST,
        owner: PythonSymbol | None,
        ref: PythonReference | None,
    ) -> None:
        parent = stack[-1].node
        outer = stack[-1].owner
        scope = outer.identity if outer else None
        if (
            isinstance(node, ast.Name)
            and node.id == "__test__"
            and isinstance(node.ctx, ast.Store)
        ):
            self.qualifications.add(scope)
        if isinstance(node, _DECL):
            assert owner is not None
            if not isinstance(parent, (ast.Module, *_DECL)):
                self.qualifications.add(owner.identity)
            if (
                outer
                and outer.kind is SymbolKind.CLASS
                and owner.name in ("__init__", "__new__")
            ):
                self.qualifications.add(scope)
            if self.enabled and eligible(owner, outer):
                self.cost.record(len(self.tests), self.cost.limits.tests)
                self.tests.add(owner.identity)
            if scope is None or scope in self.tests:
                self.bind(
                    d.Binding(
                        scope,
                        owner.name,
                        owner.reference,
                        not isinstance(parent, (ast.Module, *_DECL)),
                        declaration=owner.identity,
                    )
                )
            return
        # A walrus in a nested default/decorator can rebind the enclosing
        # name even though the expression has the nested declaration owner.
        if isinstance(node, ast.NamedExpr) and isinstance(node.target, ast.Name):
            for i in range(len(stack) - 1, 0, -1):
                if isinstance(stack[i].node, _DECL):
                    if i + 1 == len(stack) or not isinstance(
                        stack[i + 1].node, ast.stmt
                    ):
                        enclosing = stack[i - 1].owner
                        if enclosing is None or enclosing.identity in self.tests:
                            self.bind(
                                d.Binding(
                                    enclosing.identity if enclosing else None,
                                    node.target.id,
                                    ex.location(node),
                                )
                            )
                    break
        if scope is not None and scope not in self.tests:
            return
        if isinstance(node, ast.Attribute) and isinstance(
            node.ctx, ast.Store | ast.Del
        ):
            path = ex.member_path(
                node, len(stack) + 1, self.cost.limits.text - self.cost.text
            )
            if path is not None:
                self.bind(d.Binding(scope, path, ex.location(node)))
        if isinstance(node, ast.alias):
            imp = ex.imports[-1]
            self.bind(
                d.Binding(
                    scope,
                    imp.alias or imp.name.split(".")[0],
                    imp.reference,
                    not isinstance(stack[-2].node, (ast.Module, *_DECL)),
                    imp,
                )
            )
            return
        self.bindings_for(ex, node, scope)
        if scope is None:
            return
        if isinstance(node, ast.Assert):
            self.assertion(ex, scope, node)
        dynamic = isinstance(node, ast.Call) and not _named(node.func, ex)
        if ref is None and not dynamic:
            return
        assert isinstance(node, ast.expr)
        context = d.Context.BODY
        assertion = None
        child: ast.AST = node
        for frame in reversed(stack):
            ancestor = frame.node
            if isinstance(ancestor, _DECL):
                if not isinstance(child, ast.stmt):
                    context = d.Context.HEADER
                break
            if isinstance(ancestor, _DEFER) or (
                isinstance(ancestor, ast.AnnAssign) and ancestor.annotation is child
            ):
                context = d.Context.DEFERRED
            if isinstance(ancestor, ast.Assert):
                assertion = self.counts[scope]
                if context is d.Context.BODY:
                    context = (
                        d.Context.MESSAGE
                        if ancestor.msg is child
                        else d.Context.CONDITION
                    )
            child = ancestor
        self.cost.reference(len(self.pending))
        observation = d.ReferenceContext(
            scope,
            ex.location(node),
            ref.ordinal if ref is not None else None,
            d.Context.DYNAMIC if dynamic else context,
            assertion,
        )
        self.pending.append((node.lineno, node.col_offset, observation))

    def bindings_for(
        self, ex: "Extraction", node: ast.AST, scope: SymbolId | None
    ) -> None:
        names: tuple[str, ...] | list[str] = ()
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store | ast.Del):
            names = (node.id,)
        elif isinstance(node, ast.arg):
            names = (node.arg,)
        elif isinstance(node, ast.Global | ast.Nonlocal):
            names = node.names
        elif (
            isinstance(node, ast.ExceptHandler | ast.MatchAs | ast.MatchStar)
            and node.name
        ):
            names = (node.name,)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            names = (node.rest,)
        elif isinstance(node, ast.TypeVar | ast.TypeVarTuple | ast.ParamSpec):
            names = (node.name,)
        for name in names:
            ex.budget.check()
            self.bind(d.Binding(scope, name, ex.location(node)))

    def uncertain(self, ex: "Extraction") -> tuple[SymbolId, ...]:
        markers = marked(
            (s for s in ex.symbols if s.identity in self.tests), self.bindings
        )
        return tuple(
            s.identity
            for s in ex.symbols
            if s.identity in self.tests
            and (
                s.identity in markers
                or None in self.qualifications
                or s.identity in self.qualifications
                or s.parent_id in self.qualifications
            )
        )

    def ordered(self, ex: "Extraction") -> tuple[d.ReferenceContext, ...]:
        # Replace traversal ordinals with V1 source ordinals, retaining
        # the observed role and assertion independently of public uses.
        self.pending.sort(key=lambda item: (item[0], item[1]))
        positions = {ref.ordinal: i for i, (_, _, ref) in enumerate(ex.refs, 1)}
        return tuple(
            replace(context, ordinal=positions[context.ordinal])
            if context.ordinal is not None
            else context
            for _, _, context in self.pending
        )


def _named(node: ast.expr, ex: "Extraction") -> bool:
    steps = 0
    while isinstance(node, ast.Attribute):
        ex.budget.check()
        steps += 1
        admit(steps <= ex.budget.limits.depth, StopReason.DEPTH)
        admit(ex.budget.nodes + steps <= ex.budget.limits.nodes, StopReason.NODES)
        node = node.value
    return isinstance(node, ast.Name)
