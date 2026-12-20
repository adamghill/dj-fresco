"""Runtime switches and the cache generation.

    DJ_FRESCO = {
        "ENABLED": True,   # False: the app is a no-op (nothing is patched)
        "WIDGETS": True,   # <input> widgets rendered without the template engine
        "DATES": True,     # compiled date/time format strings
        "NUMBERS": True,   # number localisation fast path
        "ESCAPING": True,  # escape(), conditional_escape(), mark_safe()
        "TEXT": True,      # truncatechars on ASCII text
        "ROW_LINKS": True, # the admin changelist's links to each row
        # Switch on under a Django version this release was not tested with:
        "ALLOW_UNTESTED_DJANGO": False,
        # Keep the widget fast path on while the test runner instruments
        # Template._render (assertTemplateUsed then misses widget templates):
        "IGNORE_TEST_INSTRUMENTATION": False,
    }

`generation()` is bumped on every `setting_changed` and every autoreload
`file_changed`: anything cached that depends on settings or on which template
file a name resolves to is stamped with it and recomputed when it moves.
"""

from django.conf import settings

FEATURES = ("WIDGETS", "DATES", "NUMBERS", "ESCAPING", "TEXT", "ROW_LINKS")

# Django minor versions this release is tested against (tests/unit pass on each).
# Bump after running the suite on a new release; patch releases are covered by
# the startup self-test (selfcheck.py).
TESTED_DJANGO = ((5, 2), (6, 0), (6, 1))

_generation = 0


def generation():
    # An accessor, not a module global read via `from conf import _generation`:
    # that would copy the value at import time.
    return _generation


def bump_generation(**kwargs):
    global _generation
    _generation += 1


def options():
    raw = getattr(settings, "DJ_FRESCO", None) or {}
    out = {
        "ENABLED": bool(raw.get("ENABLED", True)),
        "IGNORE_TEST_INSTRUMENTATION": bool(raw.get("IGNORE_TEST_INSTRUMENTATION", False)),
        "ALLOW_UNTESTED_DJANGO": bool(raw.get("ALLOW_UNTESTED_DJANGO", False)),
    }
    for feature in FEATURES:
        out[feature] = bool(raw.get(feature, True))
    return out


def enabled_features():
    opts = options()
    if not opts["ENABLED"]:
        return frozenset()
    return frozenset(f for f in FEATURES if opts[f])
