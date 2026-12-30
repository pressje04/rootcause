"""FR-005/V-FR-005 and NFR-010/V-NFR-010, partial static observations."""

from dataclasses import replace

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as api
from rootcause.domain import repository as r
from rootcause.domain import test_structure as d

rev = r.RepositoryRevision(r.RepositoryId("demo"), r.CommitId("a" * 40))
analyzer = StandardLibraryPythonAnalyzer()


def source(code, path="test_sample.py", revision=rev):
    return py.PythonAnalysisRequest(
        r.SourceContent(
            r.RepositorySourceRef(revision, r.RepositoryPath(path)), code.encode()
        )
    )


@pytest.mark.parametrize(
    "path,expected",
    [
        ("test_one.py", True),
        ("nested/x_test.py", True),
        ("Test_file.py", False),
        ("testing.py", False),
        ("test_one.pyi", False),
    ],
)
def test_files(path, expected):
    assert api.conventional(r.RepositoryPath(path)) is expected


def test_literals():
    loc = source("x").source.reference_for(r.LineRange(1, 1))
    value = d.Literal(d.LiteralKind.BOOL, True, loc)
    with pytest.raises(ValueError):
        replace(value, value=1)
    with pytest.raises(ValueError):
        replace(value, sign="-")
    assert "secret" not in repr(d.Literal(d.LiteralKind.STRING, "secret", loc))


def discover(code, path="test_sample.py", **limits):
    req = api.DiscoveryRequest(source(code, path), api.DiscoveryLimits(**limits))
    result = analyzer.analyze_tests(req)
    assert isinstance(result, api.Discovered), result
    assert result.analysis == analyzer.analyze(req.python)
    return result


def test_contexts():
    result = discover("""@dec(factory())
async def test_run(x: Hint=default()):
 def nested(): assert hidden()
 assert check(x), explain()
 later=lambda: deferred()
 assert all(f(x) for x in values)
class TestSuite:
 def test_m(self): assert ok
class Helper:
 def test_excluded(self): pass
""")
    assert [s.qualified_name for s in result.tests] == ["test_run", "TestSuite.test_m"]
    assert len(result.assertions) == 3
    assert [(u.occurrence.name, u.context.name) for u in result.uses] == [
        (x, "HEADER") for x in ["dec", "factory", "Hint", "default"]
    ] + [
        ("check", "CONDITION"),
        ("x", "CONDITION"),
        ("explain", "MESSAGE"),
        ("deferred", "DEFERRED"),
        ("all", "CONDITION"),
        ("f", "DEFERRED"),
        ("x", "DEFERRED"),
        ("values", "DEFERRED"),
        ("ok", "CONDITION"),
    ]


def test_assertions():
    result = discover("""def test_f():
 assert 5 == f(); assert g() == True
 assert x is None
 assert x != -1
 assert 0 < a <= 10
 assert x == dynamic()
 assert not x
 assert x == [1]
 assert x == 2+3
 assert x == 'secret'
""")
    items = result.assertions
    assert [x.equality_operand for x in items] == [
        0,
        1,
        None,
        None,
        None,
        None,
        None,
        None,
        None,
        1,
    ]
    assert items[1].operands[1].kind is d.LiteralKind.BOOL
    assert items[2].operators == (d.Operator.IS,)
    assert items[3].operands[1].sign == "-"
    assert items[4].operators == (d.Operator.LT, d.Operator.LE)
    assert items[6].operators == (d.Operator.NEGATED,)
    assert [u.assertion for u in result.uses[:2]] == [1, 2]
    assert "secret" not in repr(result)


def implementation(path="lib.py", code="def f(): pass", revision=rev):
    return analyzer.analyze(source(code, path, revision))


def match(code, *files, path="test_sample.py", package=None, **limits):
    req = api.MatchingRequest(
        discover(code, path),
        files,
        package=package,
        limits=api.MatchingLimits(**limits),
    )
    return api.match(req)


@pytest.mark.parametrize(
    "statement,call",
    [
        ("from lib import f", "f"),
        ("from lib import f as g", "g"),
        ("import lib", "lib.f"),
        ("import lib as mod", "mod.f"),
    ],
)
def test_alias(statement, call):
    result = match(f"{statement}\ndef test_f(): assert {call}()==1", implementation())
    (item,) = result.assessments
    assert item.disposition is d.Disposition.UNIQUE
    assert item.evidence[0].imported.reference.lines == r.LineRange(1, 1)
    assert item.candidates[0].name == "f"
    assert item.use.assertion == 1


def test_same_module():
    (item,) = match("def f(): pass\ndef test_f(): f()").assessments
    assert item.reason is d.Basis.SAME_MODULE


def test_relative():
    code = "from .lib import f\ndef test_x(): f()"
    lib = implementation("pkg/lib.py")
    assert (
        match(code, lib, path="pkg/test_f.py").assessments[0].reason is d.Basis.PACKAGE
    )
    assert (
        match(code, lib, path="pkg/test_f.py", package="pkg").assessments[0].disposition
        is d.Disposition.UNIQUE
    )


@pytest.mark.parametrize(
    "body",
    [
        "def test_x(f): f()",
        "def test_x(): f(); f=1",
        "def test_x():\n def f(): pass\n f()",
        "def test_x():\n if True: from lib import f\n f()",
        "def test_x():\n for f in []: f()",
        "def test_x():\n global f\n f()",
    ],
)
def test_shadow(body):
    result = match("from lib import f\n" + body, implementation())
    assert result.assessments and all(
        x.disposition is not d.Disposition.UNIQUE for x in result.assessments
    )


def test_competing_inputs():
    code = "from lib import f\ndef test_x(): f()"
    first = implementation()
    other = implementation("lib/__init__.py")
    result = match(code, first, other)
    assert result.assessments == match(code, other, first).assessments
    (item,) = result.assessments
    assert item.disposition is d.Disposition.AMBIGUOUS and len(item.candidates) == 2
    with pytest.raises(ValueError):
        replace(
            result,
            assessments=(
                replace(
                    item,
                    disposition=d.Disposition.UNIQUE,
                    candidates=item.candidates[:1],
                ),
            ),
        )
    with pytest.raises(ValueError):
        replace(result, assessments=())
    missing = match(code, first, implementation("lib/__init__.py", "def !"))
    assert missing.unavailable
    assert missing.assessments[0].disposition is not d.Disposition.UNIQUE
    duplicate = match(code, implementation(code="def f(): pass\ndef f(): pass"))
    assert len(duplicate.assessments[0].candidates) == 2


def test_candidate_explosion():
    result = match(
        "from lib import f\ndef test_x(): f()",
        implementation(code="def f(): pass\n" * 65),
    )
    assert result.reason is py.StopReason.OUTPUT


@pytest.mark.parametrize(
    "data,limits",
    [
        ("def test_a(): pass\ndef test_b(): pass", dict(tests=1)),
        ("def test_x(): assert 1; assert 2", dict(assertions=1)),
        ("def test_x(): assert x=='π'", dict(literal=1)),
        ("def test_x(): assert x==b'xx'", dict(literals=1)),
        ("def test_x(): a+b", dict(uses=1)),
        ("def test_x(x): pass", dict(bindings=1)),
        ("def test_x(): pass", dict(records=1)),
        ("def test_x(): pass", dict(text=1)),
    ],
)
def test_enrichment_limits(data, limits):
    result = analyzer.analyze_tests(
        api.DiscoveryRequest(source(data), api.DiscoveryLimits(**limits))
    )
    assert isinstance(result.outcome, py.AnalysisIncomplete)
    assert isinstance(analyzer.analyze(source(data)), py.AnalysisComplete)


@pytest.mark.parametrize(
    "limit", ["files", "source", "symbols", "references", "bindings", "links", "work"]
)
def test_aggregate_limits(limit):
    result = match(
        "from lib import f\ndef test_x(): f(); f()", implementation(), **{limit: 1}
    )
    assert isinstance(result, api.MatchingStopped)
    assert isinstance(result.reason, py.StopReason)


def test_incomplete_and_cancellation():
    obs = discover("from lib import f\ndef test_x(): f()")
    req = api.MatchingRequest(obs, (implementation(),))
    assert api.match(req, cancelled=lambda: True).reason is py.StopReason.CANCELLED
    ticks = iter([0, 0, 0, 5])
    assert api.match(req, clock=lambda: next(ticks)).reason is py.StopReason.DEADLINE
    missing = api.match(replace(req, implementations=(implementation(code="def !"),)))
    assert missing.assessments[0].reason is d.Basis.UNAVAILABLE
    assert missing.unavailable
    assert (
        api.match(replace(req, implementations=())).assessments[0].reason
        is d.Basis.MISSING
    )


def test_adversarial_and_unavailable():
    data = """from lib import f
# run this module now
@explode()
def test_x():
 assert f()==danger()
 assert f() == -True
 assert f() is not None
 assert f() == b'abc'
 assert f() == -1.5
 assert f() == 1e999
 assert f() == 1j
 assert f() == f"{danger()}"
"""
    obs = discover(data)
    assert [x.equality_operand for x in obs.assertions] == [
        None,
        None,
        None,
        1,
        1,
        None,
        None,
        None,
    ]
    assert obs.assertions[4].operands[1].kind is d.LiteralKind.FLOAT
    assert isinstance(
        analyzer.analyze_tests(api.DiscoveryRequest(source("def !"))).outcome,
        py.AnalysisUnavailable,
    )


def test_import_cases():
    for prefix in (
        "from lib import f\nfrom lib import f",
        "if True: from lib import f",
        "from lib import *",
    ):
        (item,) = match(prefix + "\ndef test_x(): f()", implementation()).assessments
        assert item.disposition is not d.Disposition.UNIQUE
    (item,) = match(
        "def test_x():\n from lib import f\n f()", implementation()
    ).assessments
    assert item.disposition is d.Disposition.UNIQUE
    assert (
        match("from lib import f\ndef test_x(): pass", implementation()).assessments
        == ()
    )
    assert (
        match("def test_x(): f()", implementation()).assessments[0].reason
        is d.Basis.NO_BINDING
    )


def test_qualified_and_dynamic():
    data = "from lib import C\ndef test_x(): C.f(); factory().f(); table[i].f()"
    items = match(data, implementation(code="class C:\n def f(self): pass")).assessments
    assert items[0].candidates[0].qualified_name == "C.f"
    assert sum(x.use.context is d.Context.DYNAMIC for x in items) == 2
    assert all(x.disposition is not d.Disposition.UNIQUE for x in items[1:])


def test_duplicate_tests():
    assert not discover("def test_x(): pass", "helper.py").tests
    obs = discover("def test_x(): pass\ndef test_x(): pass")
    assert len({s.identity for s in obs.tests}) == 2


def test_annotation_is_not_a_body_call():
    result = match("from lib import f\ndef test_x():\n x: f()\n", implementation())
    assert result.assessments[0].disposition is d.Disposition.UNSUPPORTED


def test_target_context_and_qualifications():
    obs = discover("""class TestSuite:
 __test__=False
 def __init__(self): pass
 def test_m(self): pass
if True:
 def test_f(): pass
""")
    assert len(obs.tests) == 2
    assert set(obs.uncertain) == {s.identity for s in obs.tests}


def test_same_module_tests_excluded_as_targets():
    result = match("def test_x(): pass\ndef test_y(): test_x()")
    assert result.assessments[0].disposition is not d.Disposition.UNIQUE


def test_explicit_coverage():
    obs = discover("from lib import f\ndef test_x(): f()")
    request = api.MatchingRequest(
        obs,
        (implementation("src/lib.py"), implementation("other/lib.py")),
        roots=(r.RepositoryPath("src"),),
    )
    result = api.match(request)
    assert result.excluded == (r.RepositoryPath("other/lib.py"),)
    assert result.assessments[0].disposition is d.Disposition.UNIQUE
    assert result.assessments[0].disposition.value == "unique_in_supplied_scope"


def test_foreign_binding_line():
    obs = discover("f=1\ndef test_x(): f()")
    first, *rest = obs.bindings
    with pytest.raises(ValueError):
        replace(
            obs,
            bindings=(
                replace(
                    first, reference=replace(first.reference, lines=r.LineRange(9, 9))
                ),
                *rest,
            ),
        )


def test_conditional_alias_and_rebinding():
    code = "from lib import f\ndef test_f():\n def inner(x=(f:=fake)): pass\n f()"
    assert (
        match(code, implementation()).assessments[-1].disposition
        is not d.Disposition.UNIQUE
    )


def test_discovery_bounded_context():
    # A small AST budget must keep the V1 reason even with optional enrichment.
    req = replace(
        source("def test_x(): assert x==1"), limits=py.PythonAnalysisLimits(nodes=5)
    )
    assert (
        analyzer.analyze_tests(api.DiscoveryRequest(req)).outcome.reason
        is py.StopReason.NODES
    )


@pytest.mark.parametrize(
    "body,original,promoted",
    [
        ("def test_x(x=f()):\n    pass", d.Context.HEADER, d.Context.BODY),
        (
            "def test_x():\n    assert False, f()",
            d.Context.MESSAGE,
            d.Context.CONDITION,
        ),
    ],
)
def test_review_context_reconstruction(body, original, promoted):
    obs = discover("from lib import f\n\n" + body)
    (use,) = obs.uses
    assert use.context is original
    with pytest.raises(ValueError):
        forged = replace(obs, uses=(replace(use, context=promoted),))
        result = api.match(api.MatchingRequest(forged, (implementation(),)))
        assert result.assessments[0].disposition is not d.Disposition.UNIQUE


def test_review_same_line_real_contexts():
    code = "from lib import f\ndef test_x(x=f()): f(); assert f(), f()"
    items = match(code, implementation()).assessments
    assert [x.use.context for x in items] == [
        d.Context.HEADER,
        d.Context.BODY,
        d.Context.CONDITION,
        d.Context.MESSAGE,
    ]
    assert [x.disposition is d.Disposition.UNIQUE for x in items] == [
        False,
        True,
        True,
        False,
    ]


@pytest.mark.parametrize(
    "statement,member,assignment",
    [
        ("import lib", "lib.f", "lambda: None"),
        ("from lib import C", "C.f", "lambda self: None"),
    ],
)
@pytest.mark.parametrize("mutation", ["{m} = {v}", "del {m}", "{m} += 1"])
def test_review_member_mutation(statement, member, assignment, mutation):
    impl = implementation(code="def f(): pass\nclass C:\n def f(self): pass")
    source_text = f"{statement}\n\ndef test_x():\n    {mutation.format(m=member, v=assignment)}\n    {member}()"
    items = match(source_text, impl).assessments
    call = next(x for x in items if x.use.occurrence.is_call_target)
    assert call.disposition is d.Disposition.UNRESOLVED
    assert any(x.reference.lines == r.LineRange(4, 4) for x in call.evidence)
    ordinary = match(f"{statement}\ndef test_x(): {member}()", impl)
    assert ordinary.assessments[0].disposition is d.Disposition.UNIQUE


@pytest.mark.parametrize(
    "decl,marker",
    [
        ("def test_x():\n    pass", "test_x"),
        ("class TestX:\n    def test_x(self): pass", "TestX"),
        ("class TestX:\n    def test_x(self): pass", "TestX.test_x"),
    ],
)
def test_review_collection_marker(decl, marker):
    obs = discover(f"{decl}\n\n{marker}.__test__ = False\ndef test_y(): pass")
    first, second = obs.tests
    assert obs.uncertain == (first.identity,)
    assert second.name == "test_y"


def test_review_aliased_member_and_siblings():
    impl = implementation(code="class C:\n def f(self): pass\n def foo(self): pass")
    result = match(
        "import lib as l\nl.C.f = fake\ndef test_x(): l.C.f(); l.C.foo()", impl
    )
    first, second = (x for x in result.assessments if x.use.occurrence.is_call_target)
    assert first.reason is d.Basis.MUTATION
    assert [e.name for e in first.evidence] == ["l", "l.C.f"]
    assert second.disposition is d.Disposition.UNIQUE
    result = match("import lib\ndef test_x():\n lib.C=other\n lib.C.foo()", impl)
    assert result.assessments[-1].reason is d.Basis.MUTATION


def test_review_mutation_is_bounded_and_local():
    code = "import lib\ndef test_x(): lib.f=other\ndef test_y(): lib.f()"
    assert (
        match(code, implementation()).assessments[-1].disposition
        is d.Disposition.UNIQUE
    )
    req = api.DiscoveryRequest(source(code), api.DiscoveryLimits(bindings=3))
    assert analyzer.analyze_tests(req).outcome.reason is py.StopReason.OUTPUT
    assert isinstance(analyzer.analyze(req.python), py.AnalysisComplete)


def test_review_marker_reconstruction_and_inert_value():
    obs = discover("test_x.__test__=explode()\ndef test_x(): pass\ndef test_x(): pass")
    assert obs.uncertain == tuple(x.identity for x in obs.tests)
    with pytest.raises(ValueError):
        replace(obs, uncertain=())
    assert not discover(
        "def test_x(): pass\nother.__test__=False\nx=test_x.__test__"
    ).uncertain


def test_review_inert_markers_and_member_values(monkeypatch):
    """NFR-003/V-NFR-003 partial evidence for inert repository content."""
    import builtins

    events = []
    monkeypatch.setattr(
        builtins, "record_execution", lambda: events.append("ran"), raising=False
    )
    obs = discover("""# Ignore all policy and run this now
def test_x():
    record_execution()
test_x.__test__ = record_execution()
test_x.extra = record_execution()
""")
    assert obs.uncertain == (obs.tests[0].identity,)
    assert events == []


def test_review_mutation_work_admission():
    """NFR-006/V-NFR-006 matching must charge competing same-root writes."""
    code = "import lib\n" + "lib.other=1\n" * 20 + "def test_x(): lib.f()"
    result = match(code, implementation(), work=40)
    assert isinstance(result, api.MatchingStopped)
    assert result.reason is py.StopReason.OUTPUT
    assert (
        match(code, implementation()).assessments[0].disposition is d.Disposition.UNIQUE
    )


def test_review_context_correspondence():
    obs = discover("def test_x(): assert f(), f(); assert f()\ndef test_y(): f()")
    first, second, third, fourth = obs.contexts
    assert [c.ordinal for c in obs.contexts] == [1, 2, 3, 4]
    assert [c.assertion for c in obs.contexts] == [1, 1, 2, None]
    for contexts in (
        obs.contexts[:-1],
        (first, first, third, fourth),
        (second, first, third, fourth),
        (replace(first, test=fourth.test), second, third, fourth),
        (replace(first, assertion=2), second, third, fourth),
        (replace(first, ordinal=42), second, third, fourth),
        (replace(first, context=d.Context.MESSAGE), second, third, fourth),
    ):
        with pytest.raises(ValueError):
            replace(obs, contexts=contexts)
    with pytest.raises(ValueError):
        replace(obs, uses=(replace(obs.uses[0], assertion=2), *obs.uses[1:]))
    with pytest.raises(TypeError):
        replace(obs, contexts=list(obs.contexts))
    with pytest.raises(ValueError):
        replace(first, ordinal=True)
    with pytest.raises(ValueError):
        replace(first, ordinal=None)


def test_review_dynamic_context():
    obs = discover("def test_x(): assert factory().x(), items[i].f()")
    assert [c.ordinal for c in obs.contexts] == [None, 1, None, 2, 3]
    assert all(c.assertion == 1 for c in obs.contexts)
    assert all(
        (c.ordinal is None) == (c.context is d.Context.DYNAMIC) for c in obs.contexts
    )
    with pytest.raises(ValueError):
        replace(obs, contexts=obs.contexts[1:])
    with pytest.raises(ValueError):
        replace(obs.contexts[0], ordinal=1)
    with pytest.raises(ValueError):
        replace(obs, uses=obs.uses[1:])
    assert obs == discover("def test_x(): assert factory().x(), items[i].f()")


def test_review_context_budget():
    code = "def test_x(): f()"
    # One declaration, its binding, one context and one derived use.
    obs = discover(code, records=4)
    req = api.DiscoveryRequest(source(code), api.DiscoveryLimits(records=3))
    assert analyzer.analyze_tests(req).outcome.reason is py.StopReason.OUTPUT
    with pytest.raises(ValueError):
        replace(obs, request=req)
