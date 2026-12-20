"""Number localisation fast path vs stock."""

from decimal import Decimal
from unittest import mock

import pytest
from django.template import engines
from django.test.utils import override_settings
from django.utils import formats, numberformat, translation
from django.utils.functional import lazystr
from django.utils.safestring import SafeString
from helpers import assert_same_as_stock, count_stock_numberformat, examples, outcome, stock
from hypothesis import given, settings
from hypothesis import strategies as st

from dj_fresco import numbers

NUMBERS = [
    0,
    7,
    -7,
    1234567,
    10**25,
    True,
    0.0,
    -0.0,
    1.5,
    -1234.5678,
    1e-7,
    1e22,
    float("inf"),
    float("nan"),
    Decimal("0"),
    Decimal("-0"),
    Decimal("1234.50"),
    Decimal("-0.001"),
    Decimal("0.00000001"),
    Decimal("1E+5"),
    Decimal("1E-250"),
    Decimal("NaN"),
    Decimal("-Infinity"),
    Decimal("123456789.987654321"),
    "1234.5",
    None,
    "",
]


@pytest.mark.parametrize("lang", ["en", "de", "fr", "hi", "ar"])
@pytest.mark.parametrize("sep", [False, True])
def test_number_format(lang, sep):
    with translation.override(lang), override_settings(USE_THOUSAND_SEPARATOR=sep):
        for n in NUMBERS:
            for dp in [None, 0, 1, 2, 5]:
                for grouping in [False, True]:
                    assert_same_as_stock(
                        lambda n=n, dp=dp, g=grouping: formats.number_format(
                            n, dp, force_grouping=g
                        )
                    )
                    assert_same_as_stock(
                        lambda n=n, dp=dp: formats.number_format(n, dp, use_l10n=False)
                    )
            assert_same_as_stock(lambda n=n: formats.localize(n))


GROUPINGS = [
    0,
    1,
    3,
    -1,
    True,
    (3, 2, 0),
    (3, 0),
    (0, 3),
    (3, 0, 2),
    (2, -1),
    (),
    [3, 2],
    "3",
    None,
]


def test_numberformat_direct():
    for n in NUMBERS:
        for dp in [None, 0, 3, -1, "2"]:
            for grouping in GROUPINGS:
                assert_same_as_stock(
                    lambda n=n, dp=dp, g=grouping: numberformat.format(n, ",", dp, g, ".")
                )


def test_fast_path_is_used():
    formats.number_format(Decimal("1.5"), 2)  # warm Django's format cache
    with count_stock_numberformat() as calls:
        formats.number_format(Decimal("1234.5"), 2)
        formats.number_format(1.25)
        formats.localize(Decimal("3.14"))
    assert calls == []


@pytest.mark.parametrize("lang", ["en", "de", "hi", "en-in"])
def test_grouped_numbers_are_fast(lang):
    with translation.override(lang), override_settings(USE_THOUSAND_SEPARATOR=True):
        formats.number_format(Decimal("1.5"), 2)
        with count_stock_numberformat() as calls:
            for n in (1234567, -1234567, 123, 1234567.5, Decimal("-1234567.891")):
                formats.localize(n)
                formats.number_format(n, 2)
                formats.number_format(n, force_grouping=True)
        assert calls == []


@pytest.mark.parametrize("sep", ["", ",", ". ", "\xa0", SafeString("<"), lazystr(","), None])
def test_thousand_separators(sep):
    for n in (1234567, Decimal("-1234.5"), 12):
        assert_same_as_stock(lambda n=n: numberformat.format(n, ".", 1, 3, sep, True))


def test_mocked_get_format_is_respected():
    formats.number_format(Decimal("1.5"), 2)  # warm Django's format cache
    # A plain function, the way a project would monkeypatch it.
    with mock.patch.object(formats, "get_format", lambda *a, **k: "#"):  # noqa: PT008
        out = assert_same_as_stock(lambda: formats.number_format(Decimal("1.5"), 2))
    assert out[1] == "1#50"


def test_reset_format_cache_is_seen():
    with translation.override("de"):
        formats.number_format(Decimal("1.5"), 2)
        formats.reset_format_cache()
        with override_settings(DECIMAL_SEPARATOR="!"):
            assert_same_as_stock(lambda: formats.number_format(Decimal("1.5"), 2, use_l10n=False))
    formats.reset_format_cache()


TEMPLATE = engines["django"].from_string(
    "{{ n }}|{{ n|floatformat }}|{{ n|floatformat:2 }}|{{ n|floatformat:'-3g' }}|"
    "{{ n|floatformat:'2u' }}|{% load l10n %}{{ n|unlocalize }}|{{ n|localize }}"
)


@pytest.mark.parametrize("lang", ["en", "de"])
def test_templates(lang):
    with translation.override(lang):
        for n in NUMBERS:
            assert_same_as_stock(lambda n=n: TEMPLATE.render({"n": n}))


numbers_st = st.one_of(
    st.integers(-(10**30), 10**30),
    st.floats(allow_nan=True, allow_infinity=True),
    st.decimals(allow_nan=True, allow_infinity=True),
)


@settings(max_examples=examples(500), deadline=None)
@given(
    n=numbers_st,
    dp=st.one_of(st.none(), st.integers(0, 12)),
    grouping=st.sampled_from(GROUPINGS),
    force=st.booleans(),
    use_l10n=st.sampled_from([None, True, False]),
    sep=st.booleans(),
    lang=st.sampled_from(["en", "de", "hi"]),
)
def test_fuzz_numbers(n, dp, grouping, force, use_l10n, sep, lang):
    def run():
        return (
            outcome(lambda: numberformat.format(n, ",", dp, grouping, " ", force, use_l10n)),
            outcome(lambda: formats.number_format(n, dp, use_l10n, force)),
            outcome(lambda: formats.localize(n, use_l10n)),
        )

    with translation.override(lang), override_settings(USE_THOUSAND_SEPARATOR=sep):
        fast = run()
        with stock():
            slow = run()
    assert fast == slow


def test_uninstall_restores():
    with stock():
        assert formats.number_format is numbers.STOCK_NUMBER_FORMAT
        assert numberformat.format is numbers.STOCK_NF_FORMAT
