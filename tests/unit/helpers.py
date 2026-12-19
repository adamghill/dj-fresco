"""Differential helpers: run the same thing with and without dj_fresco."""

import contextlib
import os
from unittest import mock

from django.template import base as template_base

import dj_fresco
from dj_fresco import dates, numbers


@contextlib.contextmanager
def stock():
    """Stock Django inside the block (dj_fresco uninstalled)."""
    features = dj_fresco.stats()["features"]
    was = dj_fresco.is_installed()
    dj_fresco.uninstall()
    try:
        yield
    finally:
        if was:
            dj_fresco.install(features)


def outcome(fn):
    """(type, value) of fn()'s result, or ("raise", exception type, args)."""
    try:
        value = fn()
    except Exception as e:  # exceptions must match too
        return ("raise", type(e), _args(e))
    return (type(value), value)


def _args(e):
    return tuple(str(a) for a in e.args)


def assert_same_as_stock(fn):
    """fn() under dj_fresco == fn() under stock: same value, same type
    (SafeString vs str), or the same exception. Returns the fast outcome."""
    fast = outcome(fn)
    with stock():
        slow = outcome(fn)
    assert fast == slow, f"\nfast:  {fast!r}\nstock: {slow!r}"
    return fast


@contextlib.contextmanager
def count_template_renders():
    """Counts django.template.base.Template.render calls (the widget spy)."""
    calls = []
    real = template_base.Template.render

    def spy(self, context):
        calls.append(self.origin.template_name if self.origin else None)
        return real(self, context)

    with mock.patch.object(template_base.Template, "render", spy):
        yield calls


@contextlib.contextmanager
def count_stock_dateformat():
    """Counts calls that fell through to stock dateformat.format/time_format."""
    calls = []
    real_f, real_t = dates.STOCK_FORMAT, dates.STOCK_TIME_FORMAT

    def f(*a):
        calls.append(("format", a))
        return real_f(*a)

    def t(*a):
        calls.append(("time_format", a))
        return real_t(*a)

    with (
        mock.patch.object(dates, "STOCK_FORMAT", f),
        mock.patch.object(dates, "STOCK_TIME_FORMAT", t),
    ):
        yield calls


@contextlib.contextmanager
def count_stock_numberformat():
    calls = []
    real = numbers.STOCK_NF_FORMAT

    def f(*a, **k):
        calls.append(a)
        return real(*a, **k)

    with mock.patch.object(numbers, "STOCK_NF_FORMAT", f):
        yield calls


def examples(n):
    """Hypothesis max_examples: n normally, 50x under HYPOTHESIS_PROFILE=thorough
    (an explicit @settings(max_examples=...) would override the profile)."""
    return n * 50 if os.environ.get("HYPOTHESIS_PROFILE") == "thorough" else n
