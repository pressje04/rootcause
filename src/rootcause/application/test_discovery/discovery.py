"""Case-sensitive filename and declaration conventions only."""

from collections.abc import Iterable

from rootcause.domain.python_structure import PythonSymbol, SymbolId, SymbolKind
from rootcause.domain.repository import RepositoryPath
from rootcause.domain.test_structure import Binding


def conventional(path: RepositoryPath) -> bool:
    name = path.value.rsplit("/", 1)[-1]
    return name.endswith("_test.py") or (
        name.startswith("test_") and name.endswith(".py")
    )


def eligible(symbol: PythonSymbol, parent: PythonSymbol | None) -> bool:
    if not symbol.name.startswith("test"):
        return False
    if parent is None:
        return symbol.kind is SymbolKind.FUNCTION
    return (
        symbol.kind is SymbolKind.METHOD
        and parent.parent_id is None
        and parent.name.startswith("Test")
    )


def marked(tests: Iterable[PythonSymbol], bindings: Iterable[Binding]) -> set[SymbolId]:
    """Apply explicit module-level markers to all matching declarations."""
    names = {
        b.name.removesuffix(".__test__")
        for b in bindings
        if b.owner is None and b.name.endswith(".__test__")
    }
    return {
        s.identity
        for s in tests
        if s.qualified_name in names
        or (s.parent_id is not None and s.qualified_name.partition(".")[0] in names)
    }
