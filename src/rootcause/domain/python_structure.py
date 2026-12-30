"""Pinned Python syntax. Ownership describes containment only."""

from dataclasses import dataclass
from enum import Enum

from .identifiers import require_type
from .repository import LineRange, RepositorySourceRef


def _positive(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("positive integer required")


def _name(value: str, dotted: bool = False) -> None:
    if type(value) is not str or not all(
        part.isidentifier() for part in (value.split(".") if dotted else [value])
    ):
        raise ValueError("invalid identifier")


def _whole(ref: RepositorySourceRef) -> None:
    require_type(ref, RepositorySourceRef, "source")
    if ref.lines is not None:
        raise ValueError("whole file required")


def _range(ref: RepositorySourceRef) -> LineRange:
    require_type(ref, RepositorySourceRef, "reference")
    if ref.lines is None:
        raise ValueError("range required")
    return ref.lines


@dataclass(frozen=True, slots=True)
class SymbolId:
    source: RepositorySourceRef
    line: int
    ordinal: int

    def __post_init__(self) -> None:
        _whole(self.source)
        _positive(self.line)
        _positive(self.ordinal)


class SymbolKind(Enum):
    CLASS = "class"
    FUNCTION = "function"
    METHOD = "method"


@dataclass(frozen=True, slots=True)
class PythonSymbol:
    identity: SymbolId
    name: str
    kind: SymbolKind
    is_async: bool
    parent_id: SymbolId | None
    qualified_name: str
    reference: RepositorySourceRef

    def __post_init__(self) -> None:
        require_type(self.identity, SymbolId, "identity")
        require_type(self.kind, SymbolKind, "kind")
        _name(self.name)
        _name(self.qualified_name, True)
        lines = _range(self.reference)
        source = self.identity.source
        if (
            type(self.is_async) is not bool
            or (self.is_async and self.kind is SymbolKind.CLASS)
            or not lines.start <= self.identity.line <= lines.end
            or self.reference.revision != source.revision
            or self.reference.path != source.path
        ):
            raise ValueError("invalid declaration")
        if self.parent_id is not None:
            require_type(self.parent_id, SymbolId, "parent")


class ImportKind(Enum):
    DIRECT = "import"
    FROM = "from"


class ReferenceKind(Enum):
    NAME = "name"
    ATTRIBUTE = "attribute"


@dataclass(frozen=True, slots=True)
class _Occurrence:
    ordinal: int
    reference: RepositorySourceRef
    owner: SymbolId | None

    def __post_init__(self) -> None:
        _positive(self.ordinal)
        _range(self.reference)
        if self.owner is not None:
            require_type(self.owner, SymbolId, "owner")


@dataclass(frozen=True, slots=True)
class PythonImport(_Occurrence):
    kind: ImportKind
    module: str | None
    name: str
    alias: str | None
    level: int

    def __post_init__(self) -> None:
        _Occurrence.__post_init__(self)
        require_type(self.kind, ImportKind, "kind")
        if self.module is not None:
            _name(self.module, True)
        if self.alias is not None:
            _name(self.alias)
        if type(self.level) is not int or self.level < 0:
            raise ValueError("invalid import level")
        if self.kind is ImportKind.DIRECT:
            if self.level or self.module is not None:
                raise ValueError("invalid direct import")
            _name(self.name, True)
        else:
            if self.module is None and not self.level:
                raise ValueError("missing module")
            if self.name != "*" or self.alias is not None:
                _name(self.name)


@dataclass(frozen=True, slots=True)
class PythonReference(_Occurrence):
    kind: ReferenceKind
    name: str
    is_call_target: bool

    def __post_init__(self) -> None:
        _Occurrence.__post_init__(self)
        require_type(self.kind, ReferenceKind, "kind")
        _name(self.name, True)
        if ("." in self.name) != (self.kind is ReferenceKind.ATTRIBUTE) or type(
            self.is_call_target
        ) is not bool:
            raise ValueError("invalid reference")


@dataclass(frozen=True, slots=True)
class PythonStructure:
    source: RepositorySourceRef
    symbols: tuple[PythonSymbol, ...]
    imports: tuple[PythonImport, ...]
    references: tuple[PythonReference, ...]

    def __post_init__(self) -> None:
        _whole(self.source)
        if any(
            type(items) is not tuple
            for items in (self.symbols, self.imports, self.references)
        ):
            raise TypeError("immutable observations required")
        stack: list[PythonSymbol] = []
        previous = 0
        for i, symbol in enumerate(self.symbols, 1):
            require_type(symbol, PythonSymbol, "symbol")
            lines = _range(symbol.reference)
            while stack and _range(stack[-1].reference).end < lines.start:
                stack.pop()
            parent = stack[-1] if stack else None
            if (
                symbol.identity.source != self.source
                or symbol.identity.ordinal != i
                or lines.start <= previous
                or symbol.parent_id != (parent.identity if parent else None)
                or (parent and lines.end > _range(parent.reference).end)
                or symbol.qualified_name
                != ((parent.qualified_name + "." if parent else "") + symbol.name)
            ):
                raise ValueError("inconsistent declaration hierarchy")
            if symbol.kind is not SymbolKind.CLASS and (
                symbol.kind is SymbolKind.METHOD
            ) != bool(parent and parent.kind is SymbolKind.CLASS):
                raise ValueError("incorrect method classification")
            previous = symbol.identity.line
            stack.append(symbol)
        self._check(self.imports, PythonImport)
        self._check(self.references, PythonReference)

    def _check(self, items: tuple[_Occurrence, ...], expected: type) -> None:
        # Sweep declaration intervals in source order, including decorators.
        stack: list[PythonSymbol] = []
        index = previous = 0
        for i, item in enumerate(items, 1):
            require_type(item, expected, "occurrence")
            ref = item.reference
            lines = _range(ref)
            while (
                index < len(self.symbols)
                and _range(self.symbols[index].reference).start <= lines.start
            ):
                symbol = self.symbols[index]
                while (
                    stack
                    and _range(stack[-1].reference).end < _range(symbol.reference).start
                ):
                    stack.pop()
                stack.append(symbol)
                index += 1
            while stack and _range(stack[-1].reference).end < lines.start:
                stack.pop()
            if (
                item.ordinal != i
                or lines.start < previous
                or ref.revision != self.source.revision
                or ref.path != self.source.path
                or item.owner != (stack[-1].identity if stack else None)
                or (stack and lines.end > _range(stack[-1].reference).end)
                or (
                    index < len(self.symbols)
                    and lines.end >= _range(self.symbols[index].reference).start
                )
            ):
                raise ValueError("inconsistent occurrence")
            previous = lines.start
