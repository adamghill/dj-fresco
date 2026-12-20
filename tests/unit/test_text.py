"""Truncator.chars() and the truncatechars filter vs stock."""

import contextlib
from unittest import mock

import pytest
from django.template import engines
from django.utils import translation
from django.utils.functional import lazystr
from django.utils.safestring import SafeString
from django.utils.text import Truncator
from helpers import assert_same_as_stock, examples
from hypothesis import given, settings
from hypothesis import strategies as st

from dj_fresco import text

TEXT = "The quick brown fox jumps over the lazy dog."


class OwnSlice(str):
    """Stock reads characters by iterating, then slices."""

    def __len__(self):
        return 3


class BadStr:
    def __str__(self):
        raise ValueError("no str")


@contextlib.contextmanager
def count_stock():
    calls = []
    real = text.STOCK_TEXT_CHARS

    def spy(*args):
        calls.append(args)
        return real(*args)

    with mock.patch.object(text, "STOCK_TEXT_CHARS", spy):
        yield calls


SUFFIXES = [None, "", ".", "...", "…", "e\u0301", "[%(truncated_text)s]", "%(truncated_text)s", 5]
BAD_SUFFIXES = ["%(truncated_text)s %(missing)s", "%(truncated_text)s %", BadStr()]
LENGTHS = [1, 2, 3, 4, 10, len(TEXT) - 1, len(TEXT), len(TEXT) + 1, 1000]


@pytest.mark.parametrize("truncate", SUFFIXES + BAD_SUFFIXES)
@pytest.mark.parametrize("length", LENGTHS)
def test_ascii_is_fast(length, truncate):
    with count_stock() as calls:
        for value in (TEXT, SafeString(TEXT), lazystr(TEXT), "", "a", "fox. ...", 1234567, None):
            assert_same_as_stock(lambda v=value: Truncator(v).chars(length, truncate))
    if not isinstance(truncate, BadStr):
        assert not calls


@pytest.mark.parametrize("length", [0, -1, "5", "x", 2.9, True, None, *LENGTHS])
def test_lengths(length):
    assert_same_as_stock(lambda: Truncator(TEXT).chars(length))


@pytest.mark.parametrize(
    "value", ["café " * 5, "e\u0301" * 9, "\u0301\u0301", "日本語テキスト", "🎉" * 8]
)
def test_non_ascii_goes_to_stock(value):
    for length in LENGTHS:
        with count_stock() as calls:
            assert_same_as_stock(lambda n=length: Truncator(value).chars(n))
        assert calls


@pytest.mark.parametrize("length", [0, -1, -5, 1.5, 2, 5])
@pytest.mark.parametrize("value", [TEXT, SafeString(TEXT), OwnSlice(TEXT)])
def test_text_chars_called_directly(value, length):
    """A Truncator subclass can call it with what chars() would never pass."""
    assert_same_as_stock(lambda: Truncator("")._text_chars(length, None, value))


def test_html_and_words_unchanged():
    html = f"<p>{TEXT} <b>{TEXT}</b></p>"
    for n in LENGTHS:
        assert_same_as_stock(lambda n=n: Truncator(html).chars(n, html=True))
        assert_same_as_stock(lambda n=n: Truncator(html).words(n))


@given(
    value=st.one_of(st.text(max_size=30), st.text(st.characters(max_codepoint=127), max_size=30)),
    length=st.integers(-2, 35),
    truncate=st.one_of(st.none(), st.text(max_size=4)),
)
@settings(max_examples=examples(300), deadline=None)
def test_fuzz(value, length, truncate):
    assert_same_as_stock(lambda: Truncator(value).chars(length, truncate))


@pytest.mark.parametrize("language", ["en", "ja", "ar", None])
def test_filter(language):
    template = engines["django"].from_string(
        "{{ t|truncatechars:9 }}|{{ t|truncatechars:99 }}|{{ t|truncatechars:'x' }}"
    )
    with translation.override(language):
        for value in (TEXT, "<b>&amp; more text", SafeString("<b>&amp; more text"), 12345678901):
            assert_same_as_stock(lambda v=value: template.render({"t": v}))
