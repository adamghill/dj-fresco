# Django test-suite settings: test_sqlite + dj_fresco installed globally.
# Copied into the django checkout's tests/ directory by `just test-django-suite`.
# runtests.py builds INSTALLED_APPS itself, so install() is called here, with
# explicit features (settings aren't configured yet).
import os

from test_sqlite import *  # noqa: F403

import dj_fresco

dj_fresco.install(
    ["WIDGETS", "DATES", "NUMBERS", "ESCAPING", "TEXT", "ROW_LINKS"],
    # Exercise the widget fast path under the test runner (which instruments
    # Template._render); expect assertTemplateUsed() misses on widget templates.
    ignore_test_instrumentation=os.environ.get("DJ_FRESCO_RESPECT_INSTRUMENTATION") != "1",
)
