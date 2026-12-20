"""The startup self-test: each feature is compared with stock and switched off
if it differs."""

from unittest import mock

import pytest
from django import forms
from django.utils import dateformat, formats
from helpers import count_template_renders, stock

import dj_fresco
from dj_fresco import dates, numbers, selfcheck, widgets

TEXT = "django/forms/widgets/text.html"
PASSED = {
    "WIDGETS": None,
    "DATES": None,
    "NUMBERS": None,
    "ESCAPING": None,
    "TEXT": None,
    "ROW_LINKS": None,
}


@pytest.fixture(autouse=True)
def _fresh_self_test():
    """Each test starts from a passing self-test and leaves one behind (the
    results are kept for the process, so a failure injected here would stick)."""
    dj_fresco.run_self_test()
    yield
    if not dj_fresco.is_installed():
        dj_fresco.install()
    dj_fresco.run_self_test()
    assert dj_fresco.stats()["self_test"] == PASSED


def _textinput():
    return forms.TextInput(attrs={"class": "c"}).render("n", "v")


def test_self_test_passes_and_keeps_every_feature_on():
    assert dj_fresco.stats()["self_test"] == PASSED
    assert widgets._ON and dates._ON and numbers._ON


def test_install_runs_the_self_test():
    dj_fresco.uninstall()
    selfcheck.results.clear()
    dj_fresco.install()
    assert dj_fresco.stats()["self_test"] == PASSED


def _broken_input(context):
    return '<input type="bug">'


def test_widget_difference_switches_widgets_off():
    with stock():
        expected = _textinput()
    with mock.patch.dict(widgets._RAW, {TEXT: _broken_input}):
        failures = dj_fresco.run_self_test()
        assert failures["WIDGETS"] is not None and "TextInput" in failures["WIDGETS"]
        assert failures["DATES"] is None and failures["NUMBERS"] is None
        assert not widgets._ON
        with count_template_renders() as renders:
            assert _textinput() == expected
        assert renders


def test_date_difference_switches_dates_off():
    stock_format = dates.STOCK_FORMAT

    def broken(value, fmt):
        return "bug" if dates._ON else stock_format(value, fmt)

    with mock.patch.object(dateformat, "format", broken):
        failures = dj_fresco.run_self_test()
    assert failures["DATES"] is not None and failures["WIDGETS"] is None
    assert not dates._ON and widgets._ON and numbers._ON


def test_number_difference_switches_numbers_off():
    stock_nf = numbers.STOCK_NUMBER_FORMAT

    def broken(value, *args, **kwargs):
        return "bug" if numbers._ON else stock_nf(value, *args, **kwargs)

    with mock.patch.object(formats, "number_format", broken):
        failures = dj_fresco.run_self_test()
    assert failures["NUMBERS"] is not None
    assert not numbers._ON and dates._ON and widgets._ON


def test_reinstall_reapplies_a_failure_without_rerunning():
    with mock.patch.dict(widgets._RAW, {TEXT: _broken_input}):
        dj_fresco.run_self_test()
    assert not widgets._ON
    with mock.patch.object(selfcheck, "_first_difference", side_effect=AssertionError):
        dj_fresco.uninstall()
        dj_fresco.install()
    assert not widgets._ON
    assert dj_fresco.stats()["self_test"]["WIDGETS"] is not None


def test_rerun_switches_a_fixed_feature_back_on():
    with mock.patch.dict(widgets._RAW, {TEXT: _broken_input}):
        dj_fresco.run_self_test()
    assert not widgets._ON
    assert dj_fresco.run_self_test()["WIDGETS"] is None
    assert widgets._ON


def test_self_test_covers_every_fast_template():
    """A fast path the self-test never renders would not be protected by it."""
    seen = set()

    def spy(name, fn):
        def wrapped(context):
            seen.add(name)
            return fn(context)

        return wrapped

    spied = {name: spy(name, fn) for name, fn in widgets._RAW.items()}
    with mock.patch.dict(widgets._RAW, spied):
        for _label, fn in selfcheck._widget_cases():
            fn()
    assert set(widgets.TEMPLATES) - seen == set()
