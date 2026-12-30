# Python source analysis V1 (#41)

The application-owned [PythonSourceAnalyzer](../../src/rootcause/application/python_analysis/contracts.py)
takes one immutable request containing whole-file SourceContent, trusted limits
and the Python 3.12 V1 policy. The caller owns authorization and acquisition.
The [standard-library adapter](../../src/rootcause/adapters/python_ast/analyzer.py)
uses no reader, filesystem path, import of investigated modules, evaluation or
model. Parser and token objects stay private. Use validate_analysis with the
original request on every response, including errors. Equality includes bytes,
repository, commit, path, policy and limits. The in-memory response retains
the request. Do not serialize or log it as a report.

## Profile and locations

Use strict UTF-8, optionally prefixed by a UTF-8 BOM. Accept coding cookies
spelling utf8, utf-8 or utf_8 (case insensitive) on line one or, when line
one is blank or comment-only without a cookie, line two. Reject other codecs
without looking them up. NUL and bare CR are unsupported. Count LF including
CRLF, with no phantom final line. Empty bytes have zero lines.

On the project's Python 3.12 runtime, parse a string in exec grammar mode
with feature version 3.12. This produces syntax only. Successful parsing
does not establish compilation or runtime validity. All emitted ranges are
one-based, inclusive and bounded by the original byte source. The declaration
starts at its first logical decorator statement, found by streaming tokens
and distinguishing NEWLINE from continuation NL. This includes an opening
parenthesized decorator even if its expression starts later. The range ends
at the declaration AST end line, excluding trailing standalone comments.
Identity uses the pinned whole file, AST declaration line and one-based
declaration ordinal. It is local to that revision.

## Observations

The [domain aggregate](../../src/rootcause/domain/python_structure.py) contains
immutable tuples. Declaration and import statement traversal follows source
order, preserving alias order and duplicates. References sort by starting line,
internal UTF-8 byte column and traversal order for ties. Public ordinals are
one-based per collection. Line-only reconstruction checks ordinal sequence,
line order, ownership, containment, qualification, observed costs and limits.
It cannot prove byte-column order, authenticity, parser measurements or
exhaustiveness without analyzing the original source again.

* Named classes and functions form the parent chain. A direct function child
  of a class is a method. Async is a separate flag. Display names join AST
  identifiers with dots and can repeat. Python may normalize identifier spelling.
* Ownership means nearest containing named declaration, including its own
  decorators, defaults, annotations, type parameters and class header. Control
  blocks, lambdas and comprehensions introduce no public owner. Module-level
  occurrences have no owner. This convention says nothing about evaluation
  order, Python binding scope or reachability.
* Each direct import item retains statement range, kind, module if present,
  relative level, name and alias. A star stays literal. No dynamic import
  recognition, expansion or resolution occurs.
* Emit maximal name-rooted load chains once. In `a.b.c = x`, observe `a.b`
  and `x`. Plain store and delete names are excluded. In `f().x(y[i].z)`,
  observe `f`, `y` and `i`. Only `f` is an immediate syntactic call target.
  Suppression affects output only. No runtime targets, call graph or dependency
  links are inferred. Test discovery and candidate matching belong to #42.

## Resource and failure contract

Defaults are 1 MiB input, 50,000 lines, 100,000 AST occurrences, depth 128
(module at depth one), 64 named levels, 5,000 symbols, 5,000 import items,
20,000 references, 25,000 total records, 4 KiB per name, 2 MiB combined
UTF-8 name text and five seconds. Count both simple and qualified symbol
names, import names, modules and aliases, and rendered references. These
are text budgets, not total memory measurements. Trusted settings are
positive and capped at four times each default.

Admit bytes and lines before decoding. Iterative traversal keeps child
iterators proportional to depth and charges every occurrence including
shared context/operator objects. At checkpoints cancellation precedes deadline.
Synchronous decoding, ast.parse, individual tokenizer operations, sorting and
validation cannot be preempted cooperatively. AST limits apply after parsing.
No hard memory, wall-time or process isolation guarantee exists.

Only complete responses carry observations, including valid empty results.
Unavailable covers syntax and profile incompatibility. Incomplete covers
cooperative stops, limits and recoverable recursion or memory exhaustion.
Failure covers inconsistent parser coordinates or unexpected faults. Reasons
exclude raw exceptions and source excerpts. Discard partial observations.

## Optional test observations

[Static test discovery](test-discovery.md) adds an explicitly versioned
analyze_tests capability using the same parser and traversal. Ordinary
analyze requests retain V1 semantics and budgets. Test-body attribution
uses additional syntax context unavailable from lexical ownership alone.
