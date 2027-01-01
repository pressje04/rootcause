# RootCause

RootCause is an evidence-driven CI failure investigation project. The local CLI runs scripted investigations with bundled synthetic inputs or authorized local Git observations. It requires no credentials and makes no live model calls or repository executions.

## Prerequisites

Install Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). Use Python 3.12. The project selects the 3.12 series through `.python-version`. If you don't have a compatible interpreter, you can install a uv-managed copy with `uv python install 3.12`.

## Install and synchronize

From the repository root, run the following command after cloning and whenever you pull dependency changes.

```sh
uv sync --locked
```

This creates or updates `.venv` and installs RootCause in editable mode. The lockfile must match `pyproject.toml`. For an approved dependency change, run `uv lock`, review the changes to `uv.lock` alongside the metadata, then synchronize again. Keep both files in version control.

## Verify the installation

```sh
uv lock --check
uv run --locked python --version
uv run --locked python -I -c "import rootcause; print(rootcause.__file__)"
uv run --locked python -I -c "from importlib.metadata import version; print(version('rootcause'))"
```

Expect Python 3.12.x, a path ending in `src/rootcause/__init__.py` in this checkout, and version `0.1.0`. No shell activation or `PYTHONPATH` change is needed.

## Run a synthetic investigation

After synchronization, use the installed `rootcause` command in the project environment or run it through uv.

```sh
uv run rootcause --help
uv run rootcause scenarios
uv run rootcause scenarios --format json
uv run rootcause investigate supported
uv run rootcause investigate inconclusive
uv run rootcause investigate budget-exhausted
uv run rootcause investigate operational-failure
```

The last example intentionally exits with code 1. Each invocation starts a fresh in-memory investigation. The pricing fixture tests a synthetic rounding regression. The application controls experiment admission and evaluates the observations independently of the scripted proposals.

| Scenario | What happens | Diagnostic outcome |
|---|---|---|
| `supported` | The regression reproduces, the baseline passes, and both the rollback and targeted experiment pass. Localization covers the whole rollback. | `supported` |
| `inconclusive` | The reproduction fails with a different signature. | `inconclusive` |
| `budget-exhausted` | Three execution attempts establish localization before the execution budget runs out. | `partial` |
| `operational-failure` | The executor reports unavailability without a test result. | `operational_error` |

Text is the default. Use `--format json` for machine-readable output. For example, capture a report with the existing locked environment.

```sh
uv run --locked rootcause investigate supported --format json > report.json
```

### Process results

| Exit | Meaning |
|---|---|
| 0 | Help, discovery or ordinary completion, including partial, inconclusive and unsupported diagnoses. |
| 1 | Recorded operational failure. The report is still available on stdout. |
| 2 | Invalid arguments or unknown scenario. See stderr for usage. |
| 3 | Configuration, application, reporting or output delivery failure. |
| 130 | Cancellation or keyboard interruption. A returned cancelled snapshot produces a report with a null outcome. |

Read the diagnostic outcome from the report. A budget stop can preserve supported findings. Propagated exceptions and interruptions without a returned snapshot produce no report. Diagnostics go to stderr. The CLI renders the entire document before writing, but a failed write can leave partial output. Check the exit code and validate the document before use.

### JSON version 1

Both commands emit a single JSON object with sorted keys and integer `schema_version` 1. Check `schema` and the version before reading fields. Consumers should tolerate additive fields. Incompatible changes require a new version.

- `rootcause.scenarios` contains a `scenarios` array ordered by name. Each entry has a string `name` and `description`.
- `rootcause.investigation-report` contains the following fields. Identifiers and references are scoped to the enclosing investigation. Synthetic IDs repeat across invocations.

| Field | Meaning |
|---|---|
| `investigation` | `id`, synthetic `provenance` with repository, run, attempt and scripted capabilities, `lifecycle_state`, `diagnostic_outcome` and `stopping_reason`. An unavailable reason is null. |
| `findings` | Published `localization`, `mechanism` and `remediation`. Each has a `status` and nullable `details`. Status values are `supported`, `contradicted`, `inconclusive` and `not_evaluated`. |
| `hypotheses`, `experiments` | Arrays of model proposals and recorded experiment plans with predicted outcomes. |
| `results`, `evidence` | Arrays of observations and evidence records. Resolve `result_refs` and `evidence_refs` by `id`. Results identify experiment and attempt. Evidence points to a synthetic source or result. Raw logs and source bodies are excluded. |
| `verification_context` | Comparison metadata, observed identities by result, and independent fixture declarations by reservation sequence. Planned and observed metadata may differ. |
| `resources` | Configured limits, charged attempts and calls, cumulative scripted `elapsed_ms`, wall overrun and token totals. Cost is unknown. Each token total is null if any corresponding measurement is unknown. Zero is measured or no calls were made. |
| `history` | Separately ordered `lifecycle`, `coordination`, `settlements` and `assessments` arrays. `partial_lifecycle` flags incomplete lifecycle tracking. Coordination decisions and declarations link to settlements by `reservation_sequence`. |
| `limitations` | Synthetic workflow limitations. Look also at finding-specific scope and limitations. |

Only supported, partial and inconclusive diagnostic completions guarantee current assessment details. These include criteria, unmet criteria, reasons, evidence and result references, scope and limitations. Other terminal reports use null details. Historical assessments retain their own findings, hypothesis evaluations and comparisons and may cover only an earlier observation prefix. Their outcomes never supersede the published investigation outcome.

Settlement times are scripted offsets in milliseconds. Settlements retain per-call measurements and overruns. An execution settlement with `observation` equal to `unknown` has no attributable result. A result with `observed_outcome` equal to `unresolved` is a recorded observation. Null indicates an unavailable or inapplicable value, while an empty array means no recorded entries. Treat free-form strings in decoded JSON as data and escape them when displaying them.

## Inspect a controlled local Git repository

Run from the trusted RootCause checkout. Use only an explicitly authorized, stable local repository whose paths and identifiers are safe to display. The invocation registers one logical ID, one canonical absolute directory and just the two lowercase 40-character SHA-1 commit IDs. No branches, revision expressions, symlinked roots, linked worktrees, shallow stores, remotes or implicit parent authorization. The reader uses the native Git binary in the macOS Command Line Tools directory when present, otherwise `/usr/bin/git`. See the [local Git profile](docs/architecture/local-git-reader.md) for compatible Linux/macOS hosts and storage restrictions.

### Two-commit demonstration

The following POSIX shell example creates an isolated synthetic fixture, then reads its committed objects. It keeps the shell in the RootCause project. Only the setup commands write the fixture.

```sh
set -eu
demo=$(mktemp -d)
demo=$(cd "$demo" && pwd -P)
fixture_git() {
  GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1 \
  GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z \
  git -C "$demo" -c user.name=Fixture -c user.email=fixture@example.invalid \
      -c core.hooksPath=/dev/null "$@"
}
fixture_git init -q -b main --template= --object-format=sha1
mkdir "$demo/tests"
printf 'def calculate_price(amount):\n    return amount\n' > "$demo/pricing.py"
printf 'from pricing import calculate_price\n\ndef test_preserves_cents():\n    assert calculate_price(12.75) == 12.75\n' > "$demo/tests/test_pricing.py"
fixture_git add pricing.py tests/test_pricing.py
fixture_git commit -qm baseline
base=$(fixture_git rev-parse HEAD)
printf 'def calculate_price(amount):\n    return int(amount)\n' > "$demo/pricing.py"
fixture_git commit -qam regression
head=$(fixture_git rev-parse HEAD)

inspect_pricing() {
  uv run --locked rootcause investigate-repository \
    --repository-id pricing-demo --repository "$demo" \
    --base "$base" --head "$head" \
    --test-file tests/test_pricing.py --test-name "$1" \
    --implementation pricing.py --format "$2"
}
inspect_pricing test_preserves_cents text
inspect_pricing test_preserves_cents json
inspect_pricing test_missing text
fixture_git status --short
```

Look for the edit on line 2 of `pricing.py`, the test declaration and assertion, the candidate relationship to the implementation declaration on line 1, and the corresponding selection reasons. The last inspection reports a missing target. Git status should remain clean. The integration tests also compare fixture files, index, refs, Git metadata and dirty working-tree contents before and after inspection.

The observations come from local Git and static Python analysis. The CI input is synthetic. The one scripted reproduction passes, leaving the expected failure unreproduced and the diagnosis inconclusive. No test collection, module import, repository execution, live reasoning or model call occurs. The comparison base grants no experiment authorization. Run `uv run --locked rootcause investigate supported` separately to demonstrate verification with bundled synthetic evidence.

### Scope and accounting

Supply one exact head-relative `.py` test path and a qualified static name such as `TestPricing.test_total`. Use conventional `test_*.py` or `*_test.py` files. Duplicate declarations remain ambiguous. Repeat `--implementation` for up to eight distinct additional head-relative Python files. Only these sources and the test are analyzed. Matching uses the repository root and supplied sources, without following imports or inspecting the checkout. A missing file, unsupported syntax or incomplete analysis can leave partial context.

Preparation starts before registration and has a 30-second cooperative deadline. Endpoint comparison inspects up to 2,000 files per inventory, 100 changes, 200 source reads and 4 MiB within 15 seconds, including changed files outside the analysis scope. Analysis reads the test first, then implementations in argument order, up to 256 KiB each and 1 MiB total. The combined 5 MiB bounds logical source acquisition. Repeated successful reads count separately. Attempts include failed reads. Known bytes count returned bodies only. Internal filesystem, decompression and subprocess byte costs are unknown. Existing reader, analysis, matching and [selection](docs/architecture/context-selection.md) limits also apply.

The [investigation](docs/architecture/repository-investigation-integration.md) has a separate 10-second budget including measured collection and scripted durations. Selection and projection share the existing five-second selection allowance. Cancellation and deadlines are checked between operations. Blocking calls and cleanup can overrun. Ordered context is deterministic for identical pinned inputs, scope and equivalent budget outcomes. Elapsed times can vary and genuine timeouts can change results.

### Repository report and exits

Text is the default. JSON terminal reports use `rootcause.investigation-report` version 2, including when `repository_context` is null because no attachment was published. Version 1 synthetic commands are unchanged. The `preparation.sources` list covers all requested files. The attachment's implementation indices refer to its own ordered matching scope. A stopped collection has a stop reason and null selection. Stage availability, target uncertainty, relationship admission and deliberate selection omissions have separate fields.

Resolve each static evidence ID and equal source key through `repository_context.selection.items[].evidence_id` in the same investigation. Follow the pinned reference, declaration line and ordinal, assertion owner and ordinal, assessment number, change index and one-based edit index as applicable. Only retained changes and coordinates are shown. Omitted details, source bodies and assertion literals are unavailable. Static evidence cannot prove collection, intent or causation. Treat identifiers as untrusted local data.

A completed diagnostic outcome exits 0, including inconclusive results. A failed investigation exits 1. Registration, revision, required comparison or other operational preparation failures exit 1 with a distinct `rootcause.preparation-failure` version 1 document containing the stage, reason and accounting. Invalid arguments exit 2, internal or delivery errors 3, and cancellation or interruption 130. Reports go to stdout and sanitized diagnostics to stderr. An interruption can prevent report delivery.

## Check code quality

Run `uv sync --locked` to install the development tools. From the repository root, run these checks before submitting a change.

```sh
uv run ruff check .
uv run ruff format --check .
uv run mypy src
```

Ruff checks lint rules and formatting across source and tests, targeting Python 3.12 and 88 characters per line. The formatting check leaves files unchanged. To apply formatting, run `uv run ruff format .` and review the diff. Mypy checks application code in `src/` with strict typing enabled.

To require the existing lockfile for each check, use `uv run --locked ruff check .`, `uv run --locked ruff format --check .` and `uv run --locked mypy src`.

## Run tests

`uv sync --locked` installs pytest with the development dependencies. From the repository root, run the full suite with `uv run pytest`. Use `uv run --locked pytest` to require an up-to-date lockfile.

To run a single file or select tests by name, use either command below.

```sh
uv run pytest tests/unit/test_package.py
uv run pytest -k installed_rootcause_package
```

Place unit tests in `tests/unit/test_*.py` and name functions `test_*`. Import the installed package directly without changing `sys.path` or `PYTHONPATH`. Keep tests deterministic and independent of credentials, external services and live model calls. Follow [Red–Green–Refactor](CONTRIBUTING.md#redgreenrefactor) for behavior changes. Investigate failures and preserve the behavior each assertion checks.

## Continuous integration

The [CI workflow](.github/workflows/ci.yml) runs **Quality checks** on pull requests targeting `main` and pushes to `main`. The job runs on GitHub-hosted Ubuntu 24.04 with read-only repository access and a 10-minute timeout. A failed step fails the job and skips subsequent checks. No application credentials or live model calls are required.

CI uses Python 3.12 and uv 0.13.17. When updating uv or the runner architecture, verify and update the pinned Linux archive checksum against the [official uv release](https://github.com/astral-sh/uv/releases). To reproduce the checks locally with the same tool versions, run these commands from the repository root.

```sh
uv sync --locked
uv --version
uv run --locked python --version
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src
uv run --locked pytest
```

See [contribution standards](CONTRIBUTING.md), the [product requirements](docs/requirements/PRD.md) and the [technical design](docs/architecture/technical-design.md).
