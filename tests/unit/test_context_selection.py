"""Partial FR-005/V-FR-005, NFR-006/V-NFR-006 and NFR-008/V-NFR-008."""

from dataclasses import replace

import pytest

from rootcause.adapters.python_ast import StandardLibraryPythonAnalyzer
from rootcause.application import comparison as comp
from rootcause.application import context as ctx
from rootcause.application import python_analysis as py
from rootcause.application import test_discovery as td
from rootcause.application.contracts import CorrelationError
from rootcause.application.repository import InventorySource
from rootcause.domain import comparison as diff
from rootcause.domain import repository as r

head = r.RepositoryRevision(r.RepositoryId("demo"), r.CommitId("a" * 40))
pair = r.RevisionPair(replace(head, commit_id=r.CommitId("b" * 40)), head)
analyzer = StandardLibraryPythonAnalyzer()


def source(path, data):
    return py.PythonAnalysisRequest(
        r.SourceContent(r.RepositorySourceRef(head, r.RepositoryPath(path)), data)
    )


def request(data=b"def test_f(): assert 1; assert 2", impl=(), path="test_x.py"):
    req = td.DiscoveryRequest(source(path, data))
    result = analyzer.analyze_tests(req)
    matching = None
    if impl:
        scope = td.MatchingRequest(
            result, tuple(analyzer.analyze(source(p, s)) for p, s in impl)
        )
        matching = (scope, td.match(scope))
    return ctx.ContextRequest(
        pair,
        ctx.TestTarget(req.python.source.reference, "test_f"),
        discovery=(req, result),
        matching=matching,
    )


def test_target_and_same_line_assertions():
    req = request()
    result = ctx.select(req)
    assert result.target.status is ctx.TargetStatus.RESOLVED
    assert [(i.tier, i.assertion) for i in result.items] == [(1, None), (2, 1), (2, 2)]
    assert result == ctx.select(req)


def limited(req, **limits):
    return ctx.select(replace(req, limits=ctx.ContextLimits(**limits)))


def competing():
    return request(
        b"from lib import f\ndef test_f():\n assert f()\n f()",
        (("lib.py", b"def f(): pass\ndef f(): pass"),),
    )


def test_shared_competitors_and_exact_boundaries():
    req = competing()
    full = limited(req, items=4, reasons=6)
    assert [x.tier for x in full.items] == [1, 2, 3, 3]
    assert [[r.assessment for r in i.reasons] for i in full.items[2:]] == [
        [1, 2],
        [1, 2],
    ]
    for n in (4, 5):
        partial = limited(req, reasons=n)
        assert [x.admission for x in partial.selection.coverage.relationships] == [
            ctx.Admission.INCLUDED,
            ctx.Admission.BUDGET,
        ]
        assert all(len(i.reasons) == 1 for i in partial.items)
    short = limited(req, items=3)
    assert len(short.items) == 2
    assert all(
        x.admission is ctx.Admission.BUDGET and x.candidates == 2
        for x in short.selection.coverage.relationships
    )
    assert limited(req, text_bytes=full.selection.text_bytes) == replace(
        full,
        request=replace(
            req, limits=ctx.ContextLimits(text_bytes=full.selection.text_bytes)
        ),
    )
    assert len(limited(req, text_bytes=full.selection.text_bytes - 1).items) < 4


def test_competing_targets_and_uncertainty():
    req = request(
        b"from lib import f\ndef test_f(): assert f()\ndef test_f(): assert f()\ntest_f.__test__=False",
        (("lib.py", b"def f(): pass"),),
    )
    short = limited(req, items=1)
    assert short.target.status is ctx.TargetStatus.AMBIGUOUS
    assert len(short.target.uncertain) == 2
    assert short.items == () and short.selection.omissions.target
    assert all(
        x.admission is ctx.Admission.DEPENDENCY
        for x in short.selection.coverage.relationships
    )
    identity = req.discovery[1].tests[1].identity
    exact = ctx.select(replace(req, target=replace(req.target, identity=identity)))
    assert exact.target.status is ctx.TargetStatus.RESOLVED
    assert [x.tier for x in exact.items] == [1, 2, 3]
    assert exact.items[1].symbol == identity
    assert short.target == ctx.select(req).target


def test_incomplete_and_limits():
    req = competing()
    for limit in ("work", "files", "records", "links", "source"):
        assert limited(req, **{limit: 1}).reason is ctx.StopReason.RESOURCE
    assert ctx.select(req, cancelled=lambda: True).reason is ctx.StopReason.CANCELLED
    assert ctx.select(request(b"pass")).target.status is ctx.TargetStatus.MISSING
    assert ctx.select(request(path="lib.py")).target.status is ctx.TargetStatus.EXCLUDED
    assert (
        ctx.select(request(b"invalid !")).target.status is ctx.TargetStatus.UNAVAILABLE
    )
    assert (
        ctx.select(ctx.ContextRequest(pair, req.target)).target.status
        is ctx.TargetStatus.NOT_SUPPLIED
    )


def changed(req, start=1, end=1, deletion=False):
    src = req.discovery[0].python.source
    old = diff.FileVersion(
        replace(src.reference, revision=pair.base),
        r.FileContentId("old"),
        r.FileMode.REGULAR,
    )
    new = diff.FileVersion(src.reference, r.FileContentId("new"), old.mode)
    span = r.LineRange(start, end)
    edit = diff.LineChange(
        replace(old.reference, lines=span),
        None if deletion else replace(src.reference, lines=span),
    )
    change = diff.FileChange(
        diff.ChangeKind.MODIFIED, old, new, diff.ContentKind.TEXT, (edit,)
    )
    history = diff.AncestryAssessment(pair, diff.AncestryRelationship.BASE_ANCESTOR)
    original = comp.ComparisonRequest(pair)
    result = comp.ComparisonComplete(
        original, diff.RevisionComparison(pair, history, (change,))
    )
    return replace(
        req,
        comparison=(original, result),
        attestations=(InventorySource(src, new.content_id),),
    )


def test_attribution_and_absence():
    req = changed(request(b"def test_f():\n assert True\n assert False"), 3, 3)
    result = ctx.select(req)
    assert [i.tier for i in result.items] == [1, 2, 2, 6]
    assert [i.assertion for i in result.items[1:3]] == [2, 1]
    assert result.items[0].relevance is ctx.LineRelevance.OVERLAP
    assert result.items[2].relevance is ctx.LineRelevance.DISJOINT
    assert result.items[1].reasons[-1].edit == 1
    missing = ctx.select(replace(req, attestations=()))
    assert missing.selection.coverage.unattested == (1,)
    assert missing.items[0].relevance is ctx.LineRelevance.UNAVAILABLE
    assert len(missing.items) == 4
    proof = req.attestations[0]
    for bad in (
        replace(proof, content_id=r.FileContentId("other")),
        replace(proof, source=replace(proof.source, data=b"other")),
        replace(
            proof,
            source=replace(
                proof.source,
                reference=replace(proof.source.reference, revision=pair.base),
            ),
        ),
    ):
        with pytest.raises(ValueError):
            ctx.select(replace(req, attestations=(bad,)))


def comparison_limits(req, **limits):
    original, result = req.comparison
    original = replace(original, limits=replace(original.limits, **limits))
    return replace(req, comparison=(original, replace(result, request=original)))


@pytest.mark.parametrize("limit", [2, 3, 4])
def test_deleted_prefix_with_unchanged_tail(limit):
    # Removing two leading lines leaves both head lines unchanged.
    req = changed(request(b"def test_f():\n assert True\n"), 1, 2, deletion=True)
    req = comparison_limits(req, lines=limit)
    assert req.comparison[1].observation.changes[0].minimum_line_extents() == (2, 0)
    if limit < 4:
        with pytest.raises(CorrelationError, match="inconsistent text extent"):
            ctx.select(req)
    else:
        assert ctx.select(req).items[0].relevance is ctx.LineRelevance.DISJOINT
    missing = ctx.select(replace(req, attestations=()))
    assert missing.selection.coverage.unattested == (1,)


@pytest.mark.parametrize("limit", [3, 4])
def test_unequal_replacement_after_gap_with_unchanged_tail(limit):
    req = changed(request(b"def test_f():\n x=1\n assert x"), 2, 3)
    change = req.comparison[1].observation.changes[0]
    (edit,) = change.line_changes
    edit = replace(edit, new=replace(edit.new, lines=r.LineRange(2, 2)))
    req = with_change(req, replace(change, line_changes=(edit,)))
    req = comparison_limits(req, lines=limit)
    assert req.comparison[1].observation.changes[0].minimum_line_extents() == (3, 2)
    if limit == 3:
        with pytest.raises(CorrelationError, match="inconsistent text extent"):
            ctx.select(req)
    else:
        declaration, assertion, _ = ctx.select(req).items
        assert declaration.relevance is ctx.LineRelevance.OVERLAP
        assert assertion.relevance is ctx.LineRelevance.DISJOINT


def test_deletion_only_and_implied_extents():
    result = ctx.select(changed(request(), 2, 4, True))
    assert result.items[0].relevance is ctx.LineRelevance.DISJOINT
    assert result.items[-1].tier == 6
    with pytest.raises(ValueError):
        ctx.select(changed(request(), 3, 4, True))
    with pytest.raises(ValueError):
        ctx.select(changed(request(), 1, 2))


def test_partially_overlapping_ambiguity_groups():
    req = request(
        b"from a import f as x\nfrom b import f as x\nfrom b import f as y\nfrom c import f as y\ndef test_f():\n assert x()\n y()",
        tuple((p + ".py", b"def f(): pass") for p in "abc"),
    )
    full = limited(req, items=5, reasons=6)
    assert [i.reference.path.value for i in full.items[2:]] == ["a.py", "b.py", "c.py"]
    assert [r.assessment for r in full.items[3].reasons] == [1, 2]
    for short in (limited(req, items=4), limited(req, reasons=5)):
        assert [i.reference.path.value for i in short.items[2:]] == ["a.py", "b.py"]
        assert len(short.items[3].reasons) == 1
        first, second = short.selection.coverage.relationships
        assert first.admission is ctx.Admission.INCLUDED
        assert second.admission is ctx.Admission.BUDGET
        assert first.disposition is second.disposition and second.candidates == 2


def test_interruption_through_final_checkpoint():
    req = competing()
    checkpoints = []
    ctx.select(req, cancelled=lambda: checkpoints.append(None) or False)

    def cancel():
        checkpoints.pop()
        return not checkpoints

    assert ctx.select(req, cancelled=cancel).reason is ctx.StopReason.CANCELLED
    assert (
        ctx.select(req, clock=iter([0, 5]).__next__).reason is ctx.StopReason.DEADLINE
    )
    assert (
        ctx.select(req, clock=iter([0, 5]).__next__, cancelled=lambda: True).reason
        is ctx.StopReason.CANCELLED
    )

    def broken():
        raise RuntimeError("private")

    failed = ctx.select(req, clock=broken)
    assert failed.reason is ctx.StopReason.UNEXPECTED and "private" not in repr(failed)


def test_scope_and_incomplete_inputs():
    req = request(
        b"from lib import f\ndef test_f(): assert f()",
        (("lib.py", b"syntax !"), ("not-python", b"pass")),
    )
    result = ctx.select(req)
    coverage = result.selection.coverage
    assert coverage.unavailable == (1,) and coverage.excluded == (2,)
    assert coverage.relationships[0].admission is ctx.Admission.NO_CANDIDATES
    scope = req.matching[0]
    stopped = td.match(scope, cancelled=lambda: True)
    limited_result = ctx.select(replace(req, matching=(scope, stopped)))
    assert limited_result.selection.coverage.matching is ctx.Availability.INCOMPLETE
    assert len(limited_result.items) == 2


def test_unavailable_comparison_and_swapped_endpoints():
    from rootcause.application.repository import AvailabilityReason

    req = request()
    original = comp.ComparisonRequest(pair)
    unavailable = comp.ComparisonUnavailable(original, AvailabilityReason.MISSING)
    result = ctx.select(replace(req, comparison=(original, unavailable)))
    assert result.selection.coverage.comparison is ctx.Availability.UNAVAILABLE
    swapped = replace(original, pair=r.RevisionPair(head, pair.base))
    with pytest.raises(ValueError):
        ctx.select(
            replace(req, comparison=(swapped, replace(unavailable, request=swapped)))
        )


def test_source_charges_are_independent_of_object_sharing():
    req = changed(request())
    proof = req.attestations[0]
    size = len(proof.source.data)
    copied = replace(
        proof, source=replace(proof.source, data=bytes(bytearray(proof.source.data)))
    )
    for value in (req, replace(req, attestations=(copied,))):
        assert limited(value, source=2 * size - 1).reason is ctx.StopReason.RESOURCE
        assert limited(value, source=2 * size).items == ctx.select(req).items


def test_invalid_limits_and_mutable_collections():
    for kwargs in (
        {"items": True},
        {"items": 401},
        {"work": 0},
        {"seconds": float("nan")},
        {"seconds": float("inf")},
    ):
        with pytest.raises(ValueError):
            ctx.ContextLimits(**kwargs)
    with pytest.raises(TypeError):
        replace(request(), attestations=[])
    with pytest.raises(TypeError):
        replace(request(), discovery=list(request().discovery))


def test_change_admission_on_omitted_test_group():
    req = changed(request(b"def test_f(): assert 1\ndef test_f(): assert 2"))
    result = limited(req, items=1)
    assert result.target.status is ctx.TargetStatus.AMBIGUOUS
    assert [x.tier for x in result.items] == [6]
    assert result.selection.omissions.assertions == 2
    assert [x.kind for x in result.items[0].reasons] == [ctx.Reason.CHANGE]


def test_no_duplicate_overlap_reasons_when_group_falls_back():
    req = changed(
        request(
            b"def f():pass\ndef f():pass\ndef test_f(): assert f()",
            (("lib.py", b"pass"),),
        ),
        1,
        3,
    )
    full = ctx.select(req)
    assert [x.tier for x in full.items] == [1, 2, 3, 3, 6]
    assert all(len(set(x.reasons)) == len(x.reasons) for x in full.items)


def test_value_error_in_callback_is_sanitized():
    def broken():
        raise ValueError("sensitive")

    assert ctx.select(request(), cancelled=broken).reason is ctx.StopReason.UNEXPECTED


def with_change(req, change):
    original, result = req.comparison
    return replace(
        req,
        comparison=(
            original,
            replace(result, observation=replace(result.observation, changes=(change,))),
        ),
    )


def test_rename_mode_only_and_deleted_ownership():
    req = changed(request())
    change = req.comparison[1].observation.changes[0]
    old = replace(change.old, content_id=change.new.content_id)
    rename = diff.FileChange(
        diff.ChangeKind.RENAMED,
        replace(old, reference=replace(old.reference, path=r.RepositoryPath("old.py"))),
        change.new,
        diff.ContentKind.TEXT,
        (),
    )
    original, result = with_change(req, rename).comparison
    original = replace(original, limits=replace(original.limits, lines=1))
    multi = changed(request(b"def test_f():\n assert True"))
    multi = replace(multi, comparison=(original, replace(result, request=original)))
    assert ctx.select(multi).items[0].relevance is ctx.LineRelevance.DISJOINT
    mode = diff.FileChange(
        diff.ChangeKind.MODIFIED,
        replace(old, mode=r.FileMode.EXECUTABLE),
        change.new,
        diff.ContentKind.UNASSESSED,
        (),
    )
    assert (
        ctx.select(with_change(req, mode)).items[0].relevance
        is ctx.LineRelevance.UNASSESSED
    )
    deleted = diff.FileChange(
        diff.ChangeKind.DELETED,
        old,
        None,
        diff.ContentKind.TEXT,
        (replace(change.line_changes[0], new=None),),
    )
    with pytest.raises(ValueError):
        ctx.select(replace(with_change(req, deleted), attestations=()))


def test_upstream_file_stop_can_preserve_target():
    req = competing()
    scope = replace(req.matching[0], limits=td.MatchingLimits(files=1))
    result = ctx.select(replace(req, matching=(scope, td.match(scope))))
    assert result.selection.coverage.matching is ctx.Availability.INCOMPLETE
    assert [i.tier for i in result.items] == [1, 2]


def test_independent_changed_member_does_not_resolve_competition():
    req = competing()
    lib = req.matching[0].implementations[0].request.source
    change = changed(req).comparison[1].observation.changes[0]
    old = replace(change.old, reference=replace(lib.reference, revision=pair.base))
    new = replace(change.new, reference=lib.reference)
    span = r.LineRange(1, 1)
    edit = diff.LineChange(
        replace(old.reference, lines=span), replace(lib.reference, lines=span)
    )
    req = with_change(
        changed(req), replace(change, old=old, new=new, line_changes=(edit,))
    )
    req = replace(req, attestations=(InventorySource(lib, new.content_id),))
    result = limited(req, items=3)
    assert [x.tier for x in result.items] == [1, 2, 5]
    assert [x.kind for x in result.items[-1].reasons] == [
        ctx.Reason.CHANGE,
        ctx.Reason.OVERLAP,
    ]
    assert all(
        x.admission is ctx.Admission.BUDGET and x.disposition.value == "ambiguous"
        for x in result.selection.coverage.relationships
    )
    full = ctx.select(req)
    assert [x.relevance for x in full.items[2:4]] == [
        ctx.LineRelevance.OVERLAP,
        ctx.LineRelevance.DISJOINT,
    ]


def test_exact_nested_limits_and_empty_comparison():
    req = changed(request(b"def test_f():\n assert 1\n assert 2"))
    change = req.comparison[1].observation.changes[0]
    second = changed(req, 3, 3).comparison[1].observation.changes[0].line_changes[0]
    req = with_change(req, replace(change, line_changes=(*change.line_changes, second)))
    assert limited(req, edits=1).reason is ctx.StopReason.RESOURCE
    assert [x.edit for x in limited(req, edits=2).items[0].reasons if x.edit] == [1, 2]
    original, result = req.comparison
    empty = replace(result, observation=replace(result.observation, changes=()))
    result = ctx.select(replace(req, comparison=(original, empty), attestations=()))
    assert result.selection.coverage.comparison is ctx.Availability.COMPLETE
    assert all(x.relevance is ctx.LineRelevance.UNCHANGED for x in result.items)


def test_input_order_and_tier_precedence():
    files = (("z.py", b"def f(): pass"), ("a.py", b"def g(): pass"))
    data = b"from z import f\nfrom a import g\ndef test_f():\n g()\n assert f()"
    req = request(data, files)
    result = ctx.select(req)
    assert result == ctx.select(request(data, files[::-1]))
    assert [(i.tier, i.reference.path.value) for i in result.items[2:]] == [
        (3, "z.py"),
        (4, "a.py"),
    ]
    assert limited(req, items=3).items == result.items[:3]


def test_single_candidate_can_remain_ambiguous():
    req = request(
        b"from lib import f\nfrom lib import f\ndef test_f(): assert f()",
        (("lib.py", b"def f(): pass"),),
    )
    (group,) = ctx.select(req).selection.coverage.relationships
    assert group.candidates == 1 and group.disposition.value == "ambiguous"
    assert group.admission is ctx.Admission.INCLUDED


def test_aggregate_comparison_source_ceiling():
    req = changed(request())
    original, result = req.comparison
    original = replace(original, limits=replace(original.limits, total_bytes=1))
    with pytest.raises(ValueError):
        ctx.select(
            replace(req, comparison=(original, replace(result, request=original)))
        )


def test_deleted_prefix_requires_bytes_on_both_sides():
    data = b"def test_f():\n assert True\n"
    req = changed(request(data), 1, 2, deletion=True)
    # A base consisting of two blank lines followed by the whole head attains this bound.
    base = len(data) + 2
    total = base + len(data)
    for limits in (
        {"source": base - 1},
        {"total_bytes": len(data)},
        {"total_bytes": total - 1},
    ):
        with pytest.raises(CorrelationError):
            ctx.select(comparison_limits(req, **limits))
    assert ctx.select(comparison_limits(req, source=base, total_bytes=total)).items
    missing = replace(req, attestations=())
    assert ctx.select(
        comparison_limits(missing, total_bytes=2)
    ).selection.coverage.unattested == (1,)
    with pytest.raises(CorrelationError):
        ctx.select(comparison_limits(missing, total_bytes=1))


@pytest.mark.parametrize("field", ["cells", "total_cells"])
def test_single_replacement_matrix_boundary(field):
    req = changed(request())
    for value in (req, replace(req, attestations=())):
        with pytest.raises(CorrelationError):
            ctx.select(comparison_limits(value, **{field: 4}))
        assert ctx.select(comparison_limits(value, **{field: 5})).items


def test_two_file_aggregate_minima():
    req = changed(request())
    original, result = req.comparison
    change = result.observation.changes[0]

    def move(ref):
        return replace(ref, path=r.RepositoryPath("z.py"))

    # Both reads of the same new identity have a known size, even without z.py analysis.
    other = replace(
        change,
        old=replace(change.old, reference=move(change.old.reference)),
        new=replace(change.new, reference=move(change.new.reference)),
        line_changes=tuple(
            diff.LineChange(move(e.old), move(e.new)) for e in change.line_changes
        ),
    )
    result = replace(
        result, observation=replace(result.observation, changes=(change, other))
    )
    req = replace(req, comparison=(original, result))
    total = 2 * (len(req.attestations[0].source.data) + 1)
    for limits in ({"total_cells": 9}, {"total_bytes": total - 1}):
        with pytest.raises(CorrelationError):
            ctx.select(comparison_limits(req, **limits))
    assert ctx.select(
        comparison_limits(req, cells=5, total_cells=10, total_bytes=total)
    ).items


def test_matrix_excludes_outer_matches_but_counts_internal_gap():
    data = b"# first\ndef test_f():\n x = 1\n assert x\n# end"
    req = changed(request(data), 2, 2)
    first = req.comparison[1].observation.changes[0]
    last = changed(req, 4, 4).comparison[1].observation.changes[0]
    req = with_change(
        req, replace(first, line_changes=first.line_changes + last.line_changes)
    )
    # One 3 x 3 rectangle plus two rows of four slots.
    with pytest.raises(CorrelationError):
        ctx.select(comparison_limits(req, cells=16))
    assert ctx.select(comparison_limits(req, cells=17)).items
    # Only the unchanged bytes and one byte per replaced old line are certain.
    total = 2 * len(data) - len(b"def test_f():\n assert x\n") + 2
    assert ctx.select(comparison_limits(req, total_bytes=total)).items
    with pytest.raises(CorrelationError):
        ctx.select(comparison_limits(req, total_bytes=total - 1))


def test_binary_base_needs_at_least_one_byte_when_head_is_text():
    req = changed(request())
    change = req.comparison[1].observation.changes[0]
    req = with_change(
        req, replace(change, content_kind=diff.ContentKind.BINARY, line_changes=())
    )
    size = len(req.attestations[0].source.data)
    with pytest.raises(CorrelationError):
        ctx.select(comparison_limits(req, total_bytes=size))
    accepted = ctx.select(
        comparison_limits(req, total_bytes=size + 1, cells=1, total_cells=1)
    )
    assert accepted.items[0].relevance is ctx.LineRelevance.UNAVAILABLE


def test_no_matrix_for_empty_dimension_or_unassessed_mode():
    req = changed(request(), 1, 1, deletion=True)
    assert ctx.select(comparison_limits(req, cells=1, total_cells=1)).items
    change = req.comparison[1].observation.changes[0]
    old = replace(
        change.old, content_id=change.new.content_id, mode=r.FileMode.EXECUTABLE
    )
    mode = replace(
        change, old=old, content_kind=diff.ContentKind.UNASSESSED, line_changes=()
    )
    result = ctx.select(
        comparison_limits(
            with_change(req, mode), cells=1, total_cells=1, source=1, total_bytes=1
        )
    )
    assert result.items[0].relevance is ctx.LineRelevance.UNASSESSED
    rename = replace(
        mode,
        kind=diff.ChangeKind.RENAMED,
        old=replace(
            old, reference=replace(old.reference, path=r.RepositoryPath("previous.py"))
        ),
        content_kind=diff.ContentKind.TEXT,
    )
    moved = with_change(req, rename)
    size = len(req.attestations[0].source.data)
    assert ctx.select(
        comparison_limits(moved, cells=1, total_cells=1, total_bytes=2 * size)
    ).items
    with pytest.raises(CorrelationError):
        ctx.select(comparison_limits(moved, total_bytes=2 * size - 1))


@pytest.mark.parametrize("added", [True, False])
def test_unobserved_one_sided_text_change(added):
    req = changed(request(), 1, 3)
    change = req.comparison[1].observation.changes[0]
    (edit,) = change.line_changes
    one_side = diff.FileChange(
        diff.ChangeKind.ADDED if added else diff.ChangeKind.DELETED,
        None if added else change.old,
        change.new if added else None,
        diff.ContentKind.TEXT,
        (
            diff.LineChange(None, edit.new)
            if added
            else diff.LineChange(edit.old, None),
        ),
    )
    req = replace(with_change(req, one_side), discovery=None, attestations=())
    assert ctx.select(
        comparison_limits(req, cells=1, total_cells=1, source=3, total_bytes=3)
    ).items
    for limits in ({"source": 2}, {"total_bytes": 2}):
        with pytest.raises(CorrelationError):
            ctx.select(comparison_limits(req, **limits))
