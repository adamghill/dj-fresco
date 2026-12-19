"""dj_fresco correctness tests.

dj_fresco is installed via INSTALLED_APPS; every fast path is compared
against stock Django (dj_fresco uninstalled), never against hand-written
expected strings. pytest-django is disabled (`-p no:django` in pyproject):
its session fixtures would instrument Template._render, which switches the
widget fast path off (tests/unit/test_widgets.py covers that case on purpose).
"""

import pytest

from testapp.settings import APPS_FAST, configure, create_data

configure(APPS_FAST)

import dj_fresco


@pytest.fixture(scope="session", autouse=True)
def data():
    create_data()


@pytest.fixture(autouse=True)
def _installed():
    # Every test starts with everything installed, and leaves it that way.
    if not dj_fresco.is_installed():
        dj_fresco.install()
    assert dj_fresco.is_installed()
    yield
    if not dj_fresco.is_installed():
        dj_fresco.install()
