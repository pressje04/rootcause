# Static test discovery and candidate relationships (#42)

## Contract and scope

Use the additive [PythonTestAnalyzer](../../src/rootcause/application/test_discovery/contracts.py)
with DiscoveryRequest (static-test-discovery-v1). The caller acquires and
authorizes one whole-file PythonAnalysisRequest. StandardLibraryPythonAnalyzer
shares [V1 parsing and traversal](python-source-analysis.md) with ordinary
analysis. Only analyze_tests installs the additional observer. Discovered
retains the complete V1 result, including its exact request and measurements.
DiscoveryStopped preserves the unavailable, incomplete or failed V1 outcome.
Validate the original request with validate_discovery on every path.

The final filename must match case-sensitive test_*.py or *_test.py.
Candidates are module functions prefixed with test and direct test-prefixed
methods of module classes prefixed with Test, including async declarations.
The conventional_file flag distinguishes excluded filenames from conventional
files with zero candidates. The tests property derives the ordered declarations
from the V1 symbols. Duplicate names retain separate identities. The uncertain
tuple flags visible conditional declarations, class construction hooks and
assignments to `__test__` conservatively, without interpreting their values.
Module-level writes to `test_x.__test__`, `TestX.__test__` and
`TestX.test_x.__test__` flag every matching function, class member or method
respectively, including duplicate declarations. Reading a marker does not
set it. No alias or descriptor resolution is attempted.

**Every candidate is uncollected and unverified by this component.** No
pytest invocation, configuration, inheritance, fixture lookup, hook execution,
parameter expansion, custom collection or runtime identity is inferred.

## Assertions and uses

An assertion belongs to the nearest named test body, including control blocks,
and carries its test SymbolId, one-based ordinal and inclusive statement range.
Nested definitions own their own syntax. The observer associates references
with assertions during traversal, then reconciles occurrence ordinals after V1
source ordering. Two assertions on one line remain distinct.

The existing traversal captures immutable ReferenceContext records with
owner, pinned range, role and assertion membership. After V1 sorting, each
applicable reference ordinal must occur exactly once in source order. The
adapter derives uses from this tuple. Reconstruction checks each use against
the retained context and the corresponding V1 occurrence, including same-line
defaults, bodies, conditions and messages. Unsupported dynamic receivers
retain ordered context and use records with no V1 ordinal. They consume no
entry in the V1 reference sequence. Supported children keep their own ordinals.
No reparse or line-based inference supplies context. Validation cannot
authenticate fabricated or jointly reconstructed underlying observations.

Operator tuples preserve direct comparison chains. Operands are positional.
A missing operand observation (Python None) indicates unavailable literal
syntax. A Literal of kind NONE explicitly records the None literal. Other
kinds distinguish booleans, integers, finite floats, strings and bytes.
One unary sign on a numeric constant is retained separately. No expression,
literal evaluator, arithmetic or helper call is run. Collections, computed
values, names and calls do not yield scalar observations. Truth, negation
and compound conditions are separate forms. Only a single equality with
exactly one supported literal gives an equality_operand index (0 or 1).
Inequality, identity, membership and ordering retain their operators.
These source constraints cannot establish independent behavioral intent.
Raw bytes and literal payloads remain sensitive even when omitted from repr.
Do not serialize requests as reports or send them to a model.

Only body and assertion-condition occurrences are eligible for matching.
Headers (including decorators, defaults and annotations), assertion messages,
deferred or unsupported scopes (lambdas, comprehensions, generators, local
annotations and type aliases) and calls through unsupported receivers yield
unsupported assessments. Independently supported children remain observable.
Nested declarations do not contribute their body uses to the surrounding test.
No reachability or execution claim follows from lexical containment.

## Supplied-scope matching

[MatchingRequest](../../src/rootcause/application/test_discovery/relationships.py)
uses supplied-python-scope-v1. Supply one Discovered file plus a tuple of V1
implementation results at the same repository and commit, one per path. Pass
unavailable, incomplete and failed results through. The default import root is
the repository root. Explicit nonoverlapping RepositoryPath roots replace it.
A .py path maps to dotted identifier components, dropping a terminal __init__.
Relative imports require an explicit package matching the test path under
the selected layout. No host environment, sys.path or repository read is used.

Match each eligible reference root against module and test bindings.
Support same-file module declarations, direct imports, aliases, dotted
module prefixes, from-imports and explicit class member paths. Eligible
targets are top-level functions and classes and their directly declared
methods. Discovered tests themselves are excluded from same-file targets.
A local import must be unconditional and finish on a strictly earlier line.
A parameter, store, deletion, local declaration, capture, exception alias,
global/nonlocal directive or other competing binding can block a match
throughout a test. This intentionally over-approximates shadowing. Wildcards
and conditional imports cause abstention. No naming similarity, instance
inference, re-export traversal or fixture resolution is used. Unused imports
alone emit no edges. Implementation inputs expose V1 declarations only.
Their runtime availability, conditional reachability and rebinding are unknown.

A name-rooted attribute store, augmented assignment or deletion in the test
or its module retains a dotted binding with its pinned target range. Matching
a written path or descendant yields unresolved member_mutation with the
binding evidence. A write to `lib.f` affects `lib.f.x` but leaves `lib.foo`
alone. The conservative rule covers the entire owning scope regardless of
statement order. Writes in another test, dynamic receivers, reflective changes
and indirect mutations through other aliases are outside this rule.

Matched.assessments follow occurrence order, with candidates ordered by path
and declaration ordinal. Each retains the use, relevant binding evidence
(including the original import where applicable) and target symbols with
pinned locations. Missing bindings and modules remain unresolved.
Competing bindings, module paths and declarations preserve ambiguity.
Unique means one supported syntactic candidate **within this supplied scope**.
Matched.unavailable preserves noncomplete implementation results and
Matched.excluded lists unmappable implementation paths. Omitted files cannot
be detected. MatchingStopped distinguishes budget and cancellation stops
from unexpected failures. No partial candidate list is published on a stop.

Construction and dataclass replacement of Matched recompute the canonical
assessments against the supplied observations. validate_match additionally
checks exact request correlation. Discovery validates structure membership,
ordinal order, ranges and import evidence. These checks cannot authenticate
fabricated underlying observations, recover original same-line columns,
or prove completeness of the supplied input universe.

## Budgets

The existing V1 per-file limits and deadline continue across enrichment.
[Discovery limits](../../src/rootcause/application/test_discovery/limits.py)
default to 1,000 tests, 5,000 assertions, 10,000 bindings, 20,000 uses,
25,000 combined records, 512 KiB binding names, 4 KiB per literal and
256 KiB combined payload. Payload charges use UTF-8 with surrogatepass for
strings, byte length, integer magnitude bytes (minimum one), eight bytes
per float and one for Boolean or None. Comparison chains are additionally
bounded by the existing AST occurrence budget. Each context and its
derived use consume two combined slots in total, including dynamic receivers.
Dotted writes consume binding count and text, including separators, and
the per-name V1 size ceiling. Competing same-root writes contribute matching
work even when the member path differs.

Matching defaults to 256 participating files including the test, 16 MiB
source bytes including unsuccessful inputs, 25,000 symbols, 25,000 combined
imports and binding records, 20,000 structural references and at most
20,000 uses, 25,000 candidate links, 64 candidates per use, 250,000 work
units and five seconds. Import roots are capped by the file limit to bound
prefix scans. Work charges include file/root checks, symbol and binding
indexing, each assessment, competing evidence and candidate expansion.
The use ceiling follows V1 reference capacity. The combined record budget
bounds simultaneous expansion across categories, so individual maxima need
not all be attainable together. The matching source ceiling follows the
comparison aggregate byte allowance. Per-use fan-out and work ceilings
bound repeated lookups even when few candidates survive. Trusted overrides
must be positive and at most four times each default, following V1's
configuration convention. These maxima are not the active defaults.
Exhaustion aborts the entire operation without truncating competing targets.

Clocks and cancellation are injectable. Cancellation precedes deadline at
checkpoints. Synchronous parsing, sorting, validation and individual native
operations cannot be preempted. These ceilings are engineering defaults,
not hard process isolation, measured memory bounds or performance benchmarks.
