# RootCause

RootCause is an evidence-driven CI failure investigation project. The current package provides a development environment. Investigation functionality is still planned.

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

See [contribution standards](CONTRIBUTING.md), the [product requirements](docs/requirements/PRD.md) and the [technical design](docs/architecture/technical-design.md).
