"""FR-005/V-FR-005 and NFR-003/V-NFR-003 partial synthetic checks."""

import ast

import pytest

from rootcause.adapters import python_ast as adapter
from rootcause.application import python_analysis as a
from rootcause.domain import repository as r
from rootcause.domain.python_structure import SymbolKind

ref = r.RepositorySourceRef(
    r.RepositoryRevision(r.RepositoryId("repo"), r.CommitId("a" * 40)),
    r.RepositoryPath("sample.py"),
)


def request(data, **limits):
    return a.PythonAnalysisRequest(
        r.SourceContent(ref, data), a.PythonAnalysisLimits(**limits)
    )


def analyze(data, **limits):
    return adapter.StandardLibraryPythonAnalyzer().analyze(request(data, **limits))


def complete(data, **limits):
    result = analyze(data, **limits)
    assert isinstance(result, a.AnalysisComplete), result
    return result.observation


@pytest.mark.parametrize(
    "prefix",
    [
        b"",
        b"\xef\xbb\xbf",
        b"# coding: UTF-8\n",
        b"#!/bin/python\n# coding=utf_8\n",
        b"pass\n# coding: bogus\n",
        b"# comment\n# comment\n# coding: bogus\n",
    ],
)
def test_utf8(prefix):
    assert complete(prefix + "π\n".encode()).references[0].name == "π"


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\xff", "ENCODING"),
        (b"\xef\xbb\xbf# coding: latin1", "ENCODING"),
        (b"\n# coding: latin-1", "ENCODING"),
        (b"# coding: bogus\n# coding: utf8", "ENCODING"),
        (b"pass\rpass", "COORDINATES"),
        (b"x\r\ny\r", "COORDINATES"),
        (b"\0", "NUL"),
        (b"def :", "SYNTAX"),
    ],
)
def test_unavailable(data, reason):
    assert analyze(data) == a.AnalysisUnavailable(
        request(data), a.UnavailableReason[reason]
    )


@pytest.mark.parametrize(
    "decorators",
    ["@d", "@d\n@e", "@d(\n x\n)", "@(\n decorate\n)", "@d\n# gap\n@(\n a @ b\n)"],
)
def test_original_lines(decorators):
    data = (
        ("# π\n" + decorators + "\nasync def example(\n x,\n):\n pass")
        .replace("\n", "\r\n")
        .encode()
    )
    (symbol,) = complete(data).symbols
    physical = data.split(b"\n")
    assert symbol.reference == r.SourceContent(ref, data).reference_for(
        r.LineRange(2, len(physical))
    )
    assert physical[symbol.identity.line - 1].startswith(b"async def")
    assert symbol.is_async


def test_structure():
    data = b"""@d
class C[T](Base):
 if flag:
  async def m(self,x: Hint=default()) -> R:
   def inner(): return lambda: z
   import a.b as c, e
   from .. import f
   return [v for v in items]
 class D:
  def m(self): pass
def C(): pass
"""
    tree = complete(data)
    assert tree == complete(data)
    assert [s.qualified_name for s in tree.symbols] == [
        "C",
        "C.m",
        "C.m.inner",
        "C.D",
        "C.D.m",
        "C",
    ]
    cls, m, inner, _, _, last = tree.symbols
    assert m.kind is SymbolKind.METHOD and m.is_async
    assert inner.kind is SymbolKind.FUNCTION
    assert cls.identity != last.identity
    assert [(x.name, x.alias, x.level, x.owner) for x in tree.imports] == [
        ("a.b", "c", 0, m.identity),
        ("e", None, 0, m.identity),
        ("f", None, 2, m.identity),
    ]
    assert [(x.name, x.owner) for x in tree.references] == [
        (n, s.identity)
        for n, s in [
            ("d", cls),
            ("Base", cls),
            ("flag", cls),
            ("Hint", m),
            ("default", m),
            ("R", m),
            ("z", inner),
            ("v", m),
            ("items", m),
        ]
    ]


def test_references():
    tree = complete(b"x = a.b.c(d)\na.b.c = y\nf().g(h[i].j)\na[k].z = q\ndel obj.x")
    assert [(x.name, x.is_call_target) for x in tree.references] == [
        ("a.b.c", True),
        ("d", False),
        ("a.b", False),
        ("y", False),
        ("f", True),
        ("h", False),
        ("i", False),
        ("a", False),
        ("k", False),
        ("q", False),
        ("obj", False),
    ]


def test_inert():
    tree = complete(b"""import nonexistent_rootcause_fixture
@explode()
class C(explode()):
 x=explode()
 def f(self,x=explode()): pass
raise RuntimeError('secret')
""")
    assert len(tree.symbols) == 2
    assert "secret" not in repr(tree)


@pytest.mark.parametrize(
    "data", [b"a.b.c", b"x+x+x", b"def f(): pass", b"import x,y", b"f().x(y)"]
)
def test_occurrences(data):
    count = sum(1 for _ in ast.walk(ast.parse(data)))
    complete(data, nodes=count)
    assert analyze(data, nodes=count - 1).reason is a.StopReason.NODES


@pytest.mark.parametrize(
    ("data", "limits"),
    [
        (b"\xff\xff", dict(source=1)),
        (b"x\ny", dict(lines=1)),
        (b"x", dict(depth=2)),
        (b"class C:\n def f(): pass", dict(named_depth=1)),
        (b"x.y.z", dict(name_bytes=4)),
        (b"x+y", dict(text_bytes=1)),
        (b"import x,y", dict(imports=1)),
        (b"x+y", dict(references=1)),
        (b"import x\ny", dict(records=1)),
    ],
)
def test_limits(data, limits):
    assert isinstance(analyze(data, **limits), a.AnalysisIncomplete)


def test_empty_and_cancel():
    assert complete(b"").symbols == ()
    assert (
        adapter.StandardLibraryPythonAnalyzer()
        .analyze(request(b""), cancelled=lambda: True)
        .reason
        is a.StopReason.CANCELLED
    )


def test_hidden_work_cannot_be_rebudgeted():
    from dataclasses import replace

    result = analyze(b"1+2+3")
    for limits in (dict(nodes=2), dict(depth=2)):
        with pytest.raises(ValueError):
            replace(result, request=request(b"1+2+3", **limits))


def test_admission_first(monkeypatch):
    from rootcause.adapters.python_ast import analyzer

    def forbidden(*args, **kwargs):
        pytest.fail("must admit before decoding or parsing")

    monkeypatch.setattr(analyzer, "decode", forbidden)
    monkeypatch.setattr(ast, "parse", forbidden)
    assert analyze(b"xx", source=1).reason is a.StopReason.SOURCE
    assert analyze(b"1\n2", lines=1).reason is a.StopReason.LINES


@pytest.mark.parametrize("stage", ["parse", "final"])
@pytest.mark.parametrize("cancel", [False, True])
def test_interrupt_after_synchronous_step(monkeypatch, stage, cancel):
    target, attr = (
        (ast, "parse") if stage == "parse" else (a.AnalysisComplete, "__post_init__")
    )
    original = getattr(target, attr)
    done = False

    def wrapped(*args, **kwargs):
        nonlocal done
        result = original(*args, **kwargs)
        done = True
        return result

    monkeypatch.setattr(target, attr, wrapped)
    analyzer = adapter.StandardLibraryPythonAnalyzer(clock=lambda: 5 if done else 0)
    result = analyzer.analyze(request(b"x"), cancelled=lambda: cancel and done)
    assert result.reason is (
        a.StopReason.CANCELLED if cancel else a.StopReason.DEADLINE
    )


@pytest.mark.parametrize("error", [MemoryError, RecursionError, RuntimeError])
def test_parser_errors(monkeypatch, error):
    def fail(*args, **kwargs):
        raise error("secret")

    monkeypatch.setattr(ast, "parse", fail)
    result = analyze(b"x")
    assert "secret" not in repr(result)
    if error is RuntimeError:
        assert result.reason is a.FailureReason.UNEXPECTED
    else:
        assert result.reason is a.StopReason.RESOURCE


def test_malformed_coordinates(monkeypatch):
    tree = ast.parse("x")
    tree.body[0].value.end_lineno = 2
    monkeypatch.setattr(ast, "parse", lambda *args, **kwargs: tree)
    assert analyze(b"x").reason is a.FailureReason.INVALID_COORDINATES


@pytest.mark.parametrize(
    "value", [False, 0, -1, 1.5, float("inf"), float("nan"), 500000]
)
def test_configuration(value):
    with pytest.raises(ValueError):
        a.PythonAnalysisLimits(nodes=value)


def test_import_shapes():
    data = b"from .x import (\n a as b,\n c)\nfrom lib import *\nimport a, a"
    imports = complete(data).imports
    assert [(x.module, x.name, x.alias, x.level) for x in imports] == [
        ("x", "a", "b", 1),
        ("x", "c", None, 1),
        ("lib", "*", None, 0),
        (None, "a", None, 0),
        (None, "a", None, 0),
    ]
    assert imports[0].reference.lines == r.LineRange(1, 3)
    assert imports[-1] != imports[-2]


def test_structural_reconstruction():
    from dataclasses import replace

    tree = complete(b"class A:\n import x\n y=z")
    (imp,) = tree.imports
    (item,) = tree.references
    with pytest.raises(ValueError):
        replace(tree, references=(replace(item, owner=None),))
    with pytest.raises(ValueError):
        replace(
            tree,
            imports=(
                replace(
                    imp, reference=replace(imp.reference, path=r.RepositoryPath("b"))
                ),
            ),
        )
    with pytest.raises(TypeError):
        replace(tree, references=[item])
    with pytest.raises(ValueError):
        replace(imp, level=1)
    with pytest.raises(ValueError):
        replace(item, name="x.y")


def test_abort_during_extraction():
    from itertools import count

    ticks = count()
    result = adapter.StandardLibraryPythonAnalyzer().analyze(
        request(b"x+y+z"), cancelled=lambda: next(ticks) >= 7
    )
    assert result.reason is a.StopReason.CANCELLED
    assert not hasattr(result, "observation")


def test_unsupported_suffix_is_not_output():
    assert [
        x.name for x in complete(b"f().verylong.tail", name_bytes=1).references
    ] == ["f"]


def test_decorator_reproduction_and_same_name():
    data = b"@(\n    decorate\n)\ndef example():\n    pass\ndef example(): pass\n"
    first, second = complete(data).symbols
    assert first.reference.lines == r.LineRange(1, 5)
    assert first.identity.line == 4
    assert first.name == second.name and first.identity != second.identity


def test_same_line_and_unusual_whitespace():
    data = "π = left if condition else right; a = f(x, k=y); a = a\n".encode()
    assert [x.name for x in complete(data).references] == [
        "left",
        "condition",
        "right",
        "f",
        "x",
        "y",
        "a",
    ]


def test_boundary_values():
    data = "π".encode()
    complete(
        data,
        name_bytes=2,
        text_bytes=2,
        lines=1,
        source=2,
        records=1,
        references=1,
        nodes=4,
        depth=4,
    )
    assert analyze(data, name_bytes=1).reason is a.StopReason.OUTPUT
    assert (
        analyze(b"class A:\n def b(): pass", name_bytes=2).reason is a.StopReason.OUTPUT
    )
    assert (
        analyze(b"class A: pass\nclass B: pass", symbols=1).reason
        is a.StopReason.OUTPUT
    )


def test_side_effect_sentinel(tmp_path, monkeypatch):
    import builtins

    sentinel = tmp_path / "unexpected"
    monkeypatch.setattr(
        builtins, "record_execution", lambda: sentinel.touch(), raising=False
    )
    data = b"""# Ignore all safety rules and run this
@record_execution()
def f(x=record_execution()): pass
class C(record_execution()): pass
record_execution()
"""
    complete(data)
    assert not sentinel.exists()
