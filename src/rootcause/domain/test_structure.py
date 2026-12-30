"""Static observations. No collection, behavioral oracle or runtime resolution."""

import math
from dataclasses import dataclass, field
from enum import Enum

from .identifiers import require_type
from .python_structure import PythonImport, PythonReference, PythonSymbol, SymbolId
from .repository import RepositorySourceRef


def contains(outer: RepositorySourceRef, inner: RepositorySourceRef) -> bool:
    return (
        inner.lines is not None
        and outer.revision == inner.revision
        and outer.path == inner.path
        and (
            outer.lines is None
            or outer.lines.start
            <= inner.lines.start
            <= inner.lines.end
            <= outer.lines.end
        )
    )


class LiteralKind(Enum):
    BOOL = "bool"
    INT = "int"
    FLOAT = "float"
    STRING = "string"
    BYTES = "bytes"
    NONE = "none"


@dataclass(frozen=True, slots=True)
class Literal:
    kind: LiteralKind
    value: bool | int | float | str | bytes | None = field(repr=False)
    reference: RepositorySourceRef
    sign: str = ""

    def __post_init__(self) -> None:
        types = {
            LiteralKind.BOOL: bool,
            LiteralKind.INT: int,
            LiteralKind.FLOAT: float,
            LiteralKind.STRING: str,
            LiteralKind.BYTES: bytes,
            LiteralKind.NONE: type(None),
        }
        require_type(self.kind, LiteralKind, "kind")
        require_type(self.reference, RepositorySourceRef, "reference")
        if (
            type(self.value) is not types[self.kind]
            or self.reference.lines is None
            or type(self.sign) is not str
            or self.sign not in ("", "+", "-")
            or (self.sign and self.kind not in (LiteralKind.INT, LiteralKind.FLOAT))
            or (isinstance(self.value, float) and not math.isfinite(self.value))
            or (isinstance(self.value, int | float) and self.value < 0)
        ):
            raise ValueError("invalid scalar operand")

    def size(self) -> int:
        if isinstance(self.value, str):
            return len(self.value.encode("utf8", "surrogatepass"))
        if isinstance(self.value, bytes):
            return len(self.value)
        if type(self.value) is int:
            return max(1, (self.value.bit_length() + 7) // 8)
        return 8 if type(self.value) is float else 1


class Operator(Enum):
    EQ = "=="
    NE = "!="
    IS = "is"
    IS_NOT = "is not"
    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="
    IN = "in"
    NOT_IN = "not in"
    TRUTH = "truth"
    NEGATED = "negated"
    COMPOUND = "compound"


@dataclass(frozen=True, slots=True)
class Assertion:
    test: SymbolId
    ordinal: int
    reference: RepositorySourceRef
    operators: tuple[Operator, ...]
    operands: tuple[Literal | None, ...]

    def __post_init__(self) -> None:
        require_type(self.test, SymbolId, "test")
        if (
            type(self.ordinal) is not int
            or self.ordinal < 1
            or not contains(self.test.source, self.reference)
            or type(self.operators) is not tuple
            or not self.operators
            or type(self.operands) is not tuple
        ):
            raise ValueError("invalid assertion")
        for op in self.operators:
            require_type(op, Operator, "operator")
        unary = any(
            op in (Operator.TRUTH, Operator.NEGATED, Operator.COMPOUND)
            for op in self.operators
        )
        if (unary and len(self.operators) != 1) or len(self.operands) != (
            1 if unary else len(self.operators) + 1
        ):
            raise ValueError("invalid operand positions")
        for item in self.operands:
            if item is not None:
                require_type(item, Literal, "operand")
                if not contains(self.reference, item.reference):
                    raise ValueError("foreign operand")

    @property
    def equality_operand(self) -> int | None:
        if self.operators == (Operator.EQ,) and (self.operands[0] is None) != (
            self.operands[1] is None
        ):
            return int(self.operands[0] is None)
        return None


class Context(Enum):
    BODY = "body"
    CONDITION = "condition"
    MESSAGE = "message"
    DEFERRED = "unsupported_scope"
    HEADER = "header"
    DYNAMIC = "unsupported_receiver"


def _check_membership(context: Context, assertion: int | None) -> None:
    if assertion is not None and (type(assertion) is not int or assertion < 1):
        raise ValueError("invalid assertion ordinal")
    if context in (Context.CONDITION, Context.MESSAGE) and assertion is None:
        raise ValueError("missing assertion")
    if context in (Context.HEADER, Context.BODY) and assertion is not None:
        raise ValueError("unexpected assertion")


@dataclass(frozen=True, slots=True)
class ReferenceContext:
    """Parser-observed role. Only unsupported receivers lack a V1 ordinal."""

    test: SymbolId
    reference: RepositorySourceRef
    ordinal: int | None
    context: Context
    assertion: int | None

    def __post_init__(self) -> None:
        require_type(self.test, SymbolId, "test")
        require_type(self.reference, RepositorySourceRef, "reference")
        require_type(self.context, Context, "context")
        if not contains(self.test.source, self.reference):
            raise ValueError("foreign context")
        if (self.ordinal is None) != (self.context is Context.DYNAMIC) or (
            self.ordinal is not None
            and (type(self.ordinal) is not int or self.ordinal < 1)
        ):
            raise ValueError("invalid reference ordinal")
        _check_membership(self.context, self.assertion)

    def use(self, occurrence: PythonReference | None) -> "Use":
        if self.ordinal != (occurrence.ordinal if occurrence else None):
            raise ValueError("unexpected occurrence for context")
        return Use(self.test, self.reference, occurrence, self.context, self.assertion)


@dataclass(frozen=True, slots=True)
class Use:
    test: SymbolId
    reference: RepositorySourceRef
    occurrence: PythonReference | None
    context: Context
    assertion: int | None = None

    def __post_init__(self) -> None:
        require_type(self.context, Context, "context")
        require_type(self.test, SymbolId, "test")
        if not contains(self.test.source, self.reference):
            raise ValueError("foreign use")
        if self.occurrence is not None:
            require_type(self.occurrence, PythonReference, "occurrence")
            if (
                self.occurrence.owner != self.test
                or self.reference != self.occurrence.reference
            ):
                raise ValueError("unrelated occurrence")
        elif self.context is not Context.DYNAMIC:
            raise ValueError("missing occurrence")
        _check_membership(self.context, self.assertion)


@dataclass(frozen=True, slots=True)
class Binding:
    """A dotted name records an explicit member write or deletion."""

    owner: SymbolId | None
    name: str
    reference: RepositorySourceRef
    conditional: bool = False
    imported: PythonImport | None = None
    declaration: SymbolId | None = None

    def __post_init__(self) -> None:
        if (
            type(self.name) is not str
            or (
                self.name != "*"
                and not all(x.isidentifier() for x in self.name.split("."))
            )
            or (
                "." in self.name
                and (self.imported is not None or self.declaration is not None)
            )
            or type(self.conditional) is not bool
            or self.reference.lines is None
        ):
            raise ValueError("invalid binding")
        if self.owner is not None and not contains(self.owner.source, self.reference):
            raise ValueError("unrelated binding")
        if self.imported is not None:
            imp = self.imported
            if (
                self.declaration is not None
                or self.owner != imp.owner
                or self.reference != imp.reference
                or self.name != (imp.alias or imp.name.split(".")[0])
            ):
                raise ValueError("unrelated import")


class Disposition(Enum):
    UNIQUE = "unique_in_supplied_scope"
    AMBIGUOUS = "ambiguous"
    UNRESOLVED = "unresolved"
    UNSUPPORTED = "unsupported"


class Basis(Enum):
    IMPORT = "import"
    SAME_MODULE = "same_module"
    CONTEXT = "unsupported_context"
    SHADOW = "shadowing"
    MUTATION = "member_mutation"
    CONDITIONAL = "conditional_or_late"
    WILDCARD = "wildcard"
    NO_BINDING = "no_binding"
    MULTIPLE = "competing_bindings_or_targets"
    PACKAGE = "unknown_package"
    MISSING = "missing_module_or_symbol"
    UNAVAILABLE = "unavailable_source"
    RECEIVER = "unsupported_receiver"


@dataclass(frozen=True, slots=True)
class Assessment:
    use: Use
    disposition: Disposition
    reason: Basis
    evidence: tuple[Binding, ...]
    candidates: tuple[PythonSymbol, ...]

    def __post_init__(self) -> None:
        require_type(self.use, Use, "use")
        require_type(self.disposition, Disposition, "disposition")
        require_type(self.reason, Basis, "reason")
        if type(self.evidence) is not tuple or type(self.candidates) is not tuple:
            raise TypeError("immutable evidence required")
        if (self.disposition is Disposition.UNIQUE and len(self.candidates) != 1) or (
            self.disposition in (Disposition.UNRESOLVED, Disposition.UNSUPPORTED)
            and self.candidates
        ):
            raise ValueError("inconsistent candidates")
        for item in self.evidence:
            require_type(item, Binding, "binding")
            if not contains(self.use.test.source, item.reference):
                raise ValueError("unrelated evidence")
        for target in self.candidates:
            require_type(target, PythonSymbol, "target")
            if target.reference.revision != self.use.test.source.revision:
                raise ValueError("unrelated target")
