"""Streaming depth-first traversal. No runtime name lookup."""

import ast
from collections.abc import Iterator
from dataclasses import dataclass, replace

from rootcause.application.python_analysis.limits import Budget, StopReason, admit
from rootcause.domain import python_structure as d
from rootcause.domain.repository import LineRange, RepositorySourceRef

from .observations import Observations
from .source import CoordinatesError

type Declaration = ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(slots=True)
class _Frame:
    node: ast.AST
    children: Iterator[ast.AST]
    owner: d.PythonSymbol | None
    suppress: bool


def _chain(
    node: ast.Attribute | ast.Name,
    budget: Budget,
    depth: int,
    *,
    remaining: int | None = None,
) -> str | None:
    parts: list[str] = []
    current: ast.expr = node
    size = 0
    while isinstance(current, ast.Attribute):
        budget.check()
        depth += 1
        admit(depth <= budget.limits.depth, StopReason.DEPTH)
        admit(budget.nodes + len(parts) + 1 <= budget.limits.nodes, StopReason.NODES)
        # Retain only depth-bounded pointers until the root is known.
        size += len(current.attr) + 1
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    admit(size + len(current.id) <= budget.limits.name_bytes)
    parts.append(current.id)
    admit(
        sum(len(part.encode()) for part in parts) + len(parts) - 1
        <= min(
            budget.limits.name_bytes,
            budget.output.remaining if remaining is None else remaining,
        )
    )
    return ".".join(reversed(parts))


class Extraction:
    def __init__(
        self,
        source: RepositorySourceRef,
        lines: int,
        starts: dict[int, int],
        budget: Budget,
    ):
        self.source = source
        self.lines = lines
        self.starts = starts
        self.budget = budget
        self.symbols: list[d.PythonSymbol] = []
        self.imports: list[d.PythonImport] = []
        self.refs: list[tuple[int, int, d.PythonReference]] = []

    def member_path(
        self, node: ast.Attribute, depth: int, remaining: int
    ) -> str | None:
        return _chain(node, self.budget, depth, remaining=remaining)

    def location(self, node: ast.AST, start: int | None = None) -> RepositorySourceRef:
        if not isinstance(
            node,
            ast.stmt
            | ast.expr
            | ast.arg
            | ast.pattern
            | ast.ExceptHandler
            | ast.type_param,
        ):
            raise CoordinatesError
        end = node.end_lineno
        if (
            end is None
            or not 1 <= (start or node.lineno) <= node.lineno <= end <= self.lines
            or node.col_offset < 0
        ):
            raise CoordinatesError
        return RepositorySourceRef(
            self.source.revision, self.source.path, LineRange(start or node.lineno, end)
        )

    def declare(
        self, node: Declaration, parent: d.PythonSymbol | None
    ) -> d.PythonSymbol:
        limits = self.budget.limits
        prefix = parent.qualified_name + "." if parent else ""
        admit(prefix.count(".") < limits.named_depth, StopReason.NAMED_DEPTH)
        admit(len(prefix) + len(node.name) <= limits.name_bytes)
        qualified = prefix + node.name
        self.budget.output.reserve(
            len(self.symbols), limits.symbols, node.name, qualified
        )
        kind = d.SymbolKind.FUNCTION
        if isinstance(node, ast.ClassDef):
            kind = d.SymbolKind.CLASS
        elif parent and parent.kind is d.SymbolKind.CLASS:
            kind = d.SymbolKind.METHOD
        start = self.starts.pop(node.lineno, None)
        if bool(node.decorator_list) != (start is not None):
            raise CoordinatesError
        symbol = d.PythonSymbol(
            d.SymbolId(self.source, node.lineno, len(self.symbols) + 1),
            node.name,
            kind,
            isinstance(node, ast.AsyncFunctionDef),
            parent.identity if parent else None,
            qualified,
            self.location(node, start),
        )
        self.symbols.append(symbol)
        return symbol

    def imported(
        self,
        node: ast.Import | ast.ImportFrom,
        alias: ast.alias,
        owner: d.SymbolId | None,
    ) -> None:
        module = None
        level = 0
        kind = d.ImportKind.DIRECT
        if isinstance(node, ast.ImportFrom):
            module = node.module
            level = node.level
            kind = d.ImportKind.FROM
        self.budget.output.reserve(
            len(self.imports),
            self.budget.limits.imports,
            module,
            alias.name,
            alias.asname,
        )
        self.imports.append(
            d.PythonImport(
                len(self.imports) + 1,
                self.location(node),
                owner,
                kind,
                module,
                alias.name,
                alias.asname,
                level,
            )
        )

    def traverse(
        self, root: ast.Module, extra: Observations | None = None
    ) -> d.PythonStructure:
        self.budget.visit(1)
        stack = [_Frame(root, ast.iter_child_nodes(root), None, False)]
        while stack:
            frame = stack[-1]
            node = next(frame.children, None)
            if node is None:
                stack.pop()
                continue
            depth = len(stack) + 1
            self.budget.visit(depth)
            parent = frame.node
            owner = frame.owner
            identity = owner.identity if owner else None
            record = None
            suppress = False
            if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                owner = self.declare(node, owner)
            elif isinstance(node, ast.alias) and isinstance(
                parent, ast.Import | ast.ImportFrom
            ):
                self.imported(parent, node, identity)
            elif isinstance(node, ast.Name | ast.Attribute) and isinstance(
                node.ctx, ast.Load
            ):
                # All prefixes of a load attribute share its root. Visit them
                # for accounting, but resume emission at calls/subscripts.
                suppress = isinstance(node, ast.Attribute)
                if not frame.suppress:
                    name = _chain(node, self.budget, depth)
                    if name is not None:
                        self.budget.output.reserve(
                            len(self.refs), self.budget.limits.references, name
                        )
                        kind = (
                            d.ReferenceKind.NAME
                            if isinstance(node, ast.Name)
                            else d.ReferenceKind.ATTRIBUTE
                        )
                        target = isinstance(parent, ast.Call) and parent.func is node
                        record = d.PythonReference(
                            len(self.refs) + 1,
                            self.location(node),
                            identity,
                            kind,
                            name,
                            target,
                        )
                        self.refs.append((node.lineno, node.col_offset, record))
            if extra is not None:
                extra.visit(self, stack, node, owner, record)
            stack.append(_Frame(node, ast.iter_child_nodes(node), owner, suppress))
        if self.starts:
            raise CoordinatesError
        self.budget.check()
        self.refs.sort(key=lambda item: (item[0], item[1], item[2].ordinal))
        references = tuple(
            replace(record, ordinal=i) for i, (_, _, record) in enumerate(self.refs, 1)
        )
        self.budget.check()
        return d.PythonStructure(
            self.source, tuple(self.symbols), tuple(self.imports), references
        )
