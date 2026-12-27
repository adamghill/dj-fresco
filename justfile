import? '../django-lib-conventions/django-suite.justfile'
import? '../django-lib-conventions/release.justfile'

src := "src/dj_fresco"

# List commands
_default:
    just --list --unsorted --justfile {{ justfile() }}

# Set up .venv with the dev group (the latest Django) and install the git hooks
sync:
    uv sync
    uvx prek install

# Unit + differential + fuzz tests (in-memory SQLite)
test *ARGS:
    .venv/bin/python -m pytest tests/unit {{ ARGS }}

# The lines and branches the tests miss: test them, delete them, or leave them on purpose
coverage *ARGS:
    .venv/bin/python -m pytest tests/unit --cov=dj_fresco {{ ARGS }}

# The CI matrix (python x django) locally, via nox + uv. e.g. `just matrix -s tests-3.13`
matrix *ARGS="-s tests":
    uvx nox {{ ARGS }}

# Long fuzz run
fuzz:
    HYPOTHESIS_PROFILE=thorough .venv/bin/python -m pytest tests/unit -k fuzz

# Reintroduce known-bad variants of each fast path; every one must be caught
mutations *ARGS:
    .venv/bin/python ci/mutation_check.py {{ ARGS }}

# Before/after timings (stock vs dj_fresco, same process)
bench *ARGS:
    .venv/bin/python -m compileall -q src tests .venv/lib > /dev/null
    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/bench.py {{ ARGS }}

# Install the other template engines, each in its own venv under .cache/engines/
bench-engines-setup *ARGS:
    .venv/bin/python tests/bench/engines.py --setup {{ ARGS }}

# Stock vs dj-fresco vs other template engines (those installed by bench-engines-setup)
bench-engines *ARGS:
    .venv/bin/python -m compileall -q src tests .venv/lib > /dev/null
    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/engines.py {{ ARGS }}

# Lint Python
lint:
    .venv/bin/ruff check src tests ci noxfile.py
    .venv/bin/ruff format --check src tests ci noxfile.py

# Format Python
fmt:
    .venv/bin/ruff format src tests ci noxfile.py
    .venv/bin/ruff check --fix src tests ci noxfile.py

# Functions with a cyclomatic complexity over MAX: a reason to look, not to split. Never fails
complexity MAX="10":
    .venv/bin/ruff check --select C901 --config "lint.mccabe.max-complexity={{ MAX }}" --output-format concise --exit-zero src

# Type-check the package code with ty (tests are left out: Django's dynamic attributes)
type *ARGS="src":
    .venv/bin/ty check {{ ARGS }}

# Lint, type-check and test: run before you commit
check: lint type test

# Build the sdist and wheel into dist/
build:
    rm -rf dist && uv build

# Django's own test suite: test-django-suite, test-django-suite-all (django-lib-conventions'
# django-suite.justfile). Widgets stay on the fast path under the test runner
# unless DJ_FRESCO_RESPECT_INSTRUMENTATION=1.
suite_settings := "djfresco_sqlite"
suite_runtests_args := ""
suite_packages := ""
