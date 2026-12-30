"""Original physical decorator lines."""

import tokenize
from io import StringIO

from rootcause.application.python_analysis.limits import Budget, admit


class CoordinatesError(Exception):
    pass


def decorators(text: str, budget: Budget) -> dict[int, int]:
    """Map declaration line to first decorator, skipping continued expressions."""
    starts: dict[int, int] = {}
    if "@" not in text:
        return starts
    beginning = True
    first = None
    for token in tokenize.generate_tokens(StringIO(text).readline):
        budget.check()
        if token.type == tokenize.NEWLINE:
            beginning = True
        elif (
            token.type
            not in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT)
            and beginning
        ):
            beginning = False
            if token.string == "@":
                first = first or token.start[0]
            elif first is not None:
                if token.string not in ("def", "async", "class"):
                    raise CoordinatesError
                admit(len(starts) < budget.limits.symbols)
                starts[token.start[0]] = first
                first = None
    return starts
