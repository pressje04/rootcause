# RootCause

RootCause is an evidence-driven CI failure investigation project. The local CLI runs bundled synthetic investigations with scripted reasoning and execution. It requires no credentials and makes no live model calls or repository executions.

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
