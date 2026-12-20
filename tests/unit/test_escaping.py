"""escape(), conditional_escape() and mark_safe() vs stock, and format_html() on top of them."""

import contextlib
import pickle
import warnings
from unittest import mock

import pytest
from django.template import engines
from django.utils import html, safestring
from django.utils.functional import Promise, SimpleLazyObject, lazy, lazystr
from django.utils.safestring import SafeString
from django.utils.translation import gettext_lazy
from helpers import assert_same_as_stock, examples, outcome, stock
from hypothesis import given, settings
from hypothesis import strategies as st

from dj_fresco import escaping

NAMES = ["escape", "conditional_escape", "mark_safe"]


class Shouting(str):
    """A str subclass whose str() and format() aren't its characters."""

    def __str__(self):
        return "<SHOUT>"

    def __format__(self, spec):
        return "<FORMAT>"


class ShoutingFormat(str):
    def format(self, *args, **kwargs):
        return "<own format>"


class HtmlStr(str):
    def __html__(self):
        return "<b>own html</b>"


class Html:
    def __html__(self):
        return "<b>own html</b>"


class SafeSub(SafeString):
    pass


class BadStr:
    def __str__(self):
        raise ValueError("no str")


VALUES = {
    "str": "a<b>&\"c'd é",
    "plain": "nothing to escape",
    "empty": "",
    "safe": SafeString("<i>&amp;</i>"),
    "safe subclass": SafeSub("<i>&amp;</i>"),
    "str subclass": Shouting("<x>"),
    "str with __html__": HtmlStr("<x>"),
    "object with __html__": Html(),
    "lazy str": lazystr("<lazy>"),
    "lazy safe": lazy(lambda: SafeString("<lazy>"), SafeString)(),
    "gettext_lazy": gettext_lazy("Date:"),
    "SimpleLazyObject": SimpleLazyObject(lambda: "<slo>"),
    "int": 1234,
    "float": 1.5,
    "bool": True,
    "None": None,
    "bytes": b"<x>",
    "list": ["<x>"],
    "bad str": BadStr(),
}


def call(name):
    """The function as callers see it now: the replacement, or stock inside stock()."""
    return getattr(html, name)


def settled(value):
    """A lazy result compares by value only, so compare what it evaluates to as well."""
    if isinstance(value, Promise):
        return ("lazy", type(str(value)), str(value), outcome(value.__html__))
    return (type(value), value)


@pytest.mark.parametrize("value", VALUES.values(), ids=VALUES.keys())
@pytest.mark.parametrize("name", NAMES)
def test_one_argument_functions(name, value):
    assert_same_as_stock(lambda: settled(call(name)(value)))


@pytest.mark.parametrize("value", VALUES.values(), ids=VALUES.keys())
def test_format_html(value):
    safe = SafeString(' class="x"')
    assert_same_as_stock(lambda: settled(html.format_html("<b{}>{}</b>", safe, value)))
    assert_same_as_stock(lambda: settled(html.format_html("<b>{v}</b>", v=value)))
    assert_same_as_stock(lambda: settled(html.format_html("{0!r} {0:>20}", value)))


@pytest.mark.parametrize(
    "fmt",
    [SafeString("<b>{}</b>"), ShoutingFormat("<b>{}</b>"), lazystr("<b>{}</b>"), b"{}", None],
    ids=["safe", "subclass", "lazy", "bytes", "None"],
)
def test_format_html_with_an_unusual_format_string(fmt):
    assert_same_as_stock(lambda: settled(html.format_html(fmt, "<x>")))


@pytest.mark.parametrize(
    "fn",
    [
        lambda: html.format_html("{} {}", "one"),
        lambda: html.format_html("{", "x"),
        lambda: html.format_html(),
        lambda: html.escape(),
        lambda: html.escape("a", "b"),
        lambda: html.escape(text="<x>"),
        lambda: html.conditional_escape(text="<x>"),
        lambda: html.mark_safe(s="<x>"),
        lambda: html.format_html(format_string="<b>{v}</b>", v="<x>"),
    ],
)
def test_calling_conventions_and_errors(fn):
    assert_same_as_stock(fn)


def test_format_html_without_arguments_warns_at_the_caller():
    """Deprecated in Django 5.2, a TypeError since 6.0."""

    def run():
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            result = outcome(lambda: html.format_html("<b>x</b>"))
        return result, [(w.category, str(w.message), w.filename) for w in caught]

    fast = run()
    with stock():
        assert fast == run()


def test_mark_safe_as_a_decorator():
    def run():
        @safestring.mark_safe
        def label():
            return "<b>"

        return settled(label()), label.__name__

    assert_same_as_stock(run)


def test_format_html_join_and_templates():
    t = engines["django"].from_string("{{ a }}{{ b }}{{ a|escape }}{{ a|safe }}{{ n }}")
    context = {"a": "<a>&", "b": SafeString("<b>"), "n": 3}
    assert_same_as_stock(lambda: t.render(context))
    assert_same_as_stock(
        lambda: html.format_html_join("<br>", "<li>{}</li>", [("<x>",), (SafeString("<y>"),)])
    )


# --- the fast path runs, and only when it should ---------------------------------


@contextlib.contextmanager
def count_stock_calls():
    calls = []
    names = ["STOCK_ESCAPE", "STOCK_CONDITIONAL_ESCAPE", "STOCK_MARK_SAFE"]

    def spy(name, real):
        def wrapper(*args, **kwargs):
            calls.append(name)
            return real(*args, **kwargs)

        return wrapper

    with contextlib.ExitStack() as stack:
        for name in names:
            stack.enter_context(
                mock.patch.object(escaping, name, spy(name, getattr(escaping, name)))
            )
        yield calls


def test_stock_is_never_called():
    with count_stock_calls() as calls:
        for value in VALUES.values():
            for name in NAMES:
                settled(outcome(lambda n=name, v=value: settled(call(n)(v))))
            outcome(lambda v=value: html.format_html("<b>{}</b>", v))
        engines["django"].from_string("{{ a }}").render({"a": "<a>"})
    assert calls == []


@pytest.mark.parametrize("name", NAMES)
def test_lazy_strings_are_evaluated_as_late_as_in_stock(name):
    def run():
        seen = []
        result = call(name)(lazy(lambda: seen.append(1) or "<x>", str)())
        before = len(seen)
        return before, str(result), len(seen)

    assert_same_as_stock(run)


# --- looking like Django's functions ------------------------------------------------


@pytest.mark.parametrize("name", ["escape", "conditional_escape"])
def test_a_replaced_function_is_used(name):
    """Stock looks these up in django.utils.html on every call."""

    def run():
        with mock.patch.object(html, name, return_value=SafeString("replaced")):
            return [
                html.format_html("<b>{}</b>", "<x>"),
                html.conditional_escape("<x>"),
                html.conditional_escape(5),
            ]

    assert_same_as_stock(run)


@pytest.mark.parametrize("name", NAMES)
def test_name_module_and_pickle_are_djangos(name):
    fn = call(name)
    assert fn is getattr(escaping, name)
    assert pickle.loads(pickle.dumps(fn)) is fn
    assert_same_as_stock(lambda: (call(name).__module__, call(name).__qualname__))


# --- fuzz ------------------------------------------------------------------------------

text = st.text(alphabet=st.sampled_from(list("aZ0 <>&'\"=/\\\n\té%{}")), max_size=12)
values = st.one_of(
    text,
    text.map(SafeString),
    text.map(Shouting),
    text.map(HtmlStr),
    text.map(lazystr),
    st.integers(),
    st.none(),
    st.booleans(),
)


@settings(max_examples=examples(400), deadline=None)
@given(
    fmt=st.one_of(st.sampled_from(["{}{}", "<b {}>{}</b>", "{1}{0}", "{:>5}{}"]), text),
    args=st.lists(values, min_size=1, max_size=3),
)
def test_fuzz_matches_stock(fmt, args):
    def run():
        one = [outcome(lambda n=n, a=a: settled(call(n)(a))) for n in NAMES for a in args]
        return one, outcome(lambda: settled(html.format_html(fmt, *args)))

    fast = run()
    with stock():
        assert fast == run()
