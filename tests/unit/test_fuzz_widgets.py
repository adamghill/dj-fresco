"""Differential fuzz: random attrs/values/names through every <input> widget."""

import datetime as dt
from decimal import Decimal

from django import forms
from django.utils.functional import lazy
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext_lazy
from helpers import examples, outcome, stock
from hypothesis import given, settings
from hypothesis import strategies as st

WIDGETS = [
    forms.TextInput,
    forms.NumberInput,
    forms.EmailInput,
    forms.HiddenInput,
    forms.PasswordInput,
    forms.CheckboxInput,
    forms.DateInput,
    forms.DateTimeInput,
    forms.TimeInput,
    forms.URLInput,
]

# Characters that matter to HTML escaping plus some unicode and whitespace.
text = st.text(alphabet=st.sampled_from(list("aZ09 -_<>&'\"=/\\\n\té %{}")), max_size=12)
names = st.one_of(text, text.map(mark_safe))
values = st.one_of(
    st.none(),
    st.booleans(),
    text,
    text.map(mark_safe),
    st.integers(-(10**20), 10**20),
    st.floats(allow_nan=True, allow_infinity=True),
    st.decimals(allow_nan=True, allow_infinity=True, places=None),
    st.sampled_from([gettext_lazy("Date:"), gettext_lazy("Yes"), [1], ("a",), b"x"]),
    text.map(lambda s: lazy(lambda: s, str)()),
    text.map(lambda s: lazy(lambda: mark_safe(s), SafeString)()),
    st.dates(),
    st.datetimes(),
    st.times(),
)
attrs = st.dictionaries(st.one_of(names, st.sampled_from(["items", "type", 3])), values, max_size=5)


@settings(max_examples=examples(400), deadline=None)
@given(
    cls=st.sampled_from(WIDGETS),
    init=st.one_of(st.none(), attrs),
    extra=st.one_of(st.none(), attrs),
    name=st.one_of(names, st.integers(0, 10)),
    value=values,
)
def test_widget_render_matches_stock(cls, init, extra, name, value):
    def run():
        return cls(init).render(name, value, extra)

    fast = outcome(run)
    with stock():
        slow = outcome(run)
    assert fast == slow


@settings(max_examples=examples(200), deadline=None)
@given(value=values, attrs=st.one_of(st.none(), attrs))
def test_checkbox_with_check_test_matches_stock(value, attrs):
    def run():
        return forms.CheckboxInput(attrs, lambda v: bool(v) and v != "0").render("c", value)

    fast = outcome(run)
    with stock():
        slow = outcome(run)
    assert fast == slow


def test_value_pools_cover_supported_types():
    # Keep the fuzzer honest: these are rendered by the fast path, not just fallbacks.
    from helpers import count_template_renders

    for v in ["a", mark_safe("<b>"), 1, 1.5, Decimal("1.0"), None, True, gettext_lazy("Yes")]:
        with count_template_renders() as calls:
            forms.TextInput({"data-v": v}).render("n", v)
        assert calls == [], v
    assert dt  # (dates/times are formatted by format_value before rendering)


labels = st.one_of(
    text,
    text.map(mark_safe),
    text.map(lambda s: lazy(lambda: s, str)()),
    text.map(lambda s: lazy(lambda: mark_safe(s), SafeString)()),
    st.integers(-5, 5000),
    st.sampled_from([gettext_lazy("Yes"), None, ""]),
)
option_values = st.one_of(
    st.none(), st.booleans(), text, text.map(mark_safe), st.integers(-3, 3000)
)
flat = st.tuples(option_values, labels)
choices = st.lists(
    st.one_of(flat, st.tuples(st.one_of(labels, st.integers(0, 3)), st.lists(flat, max_size=3))),
    max_size=5,
)
selected = st.one_of(st.none(), option_values, st.lists(option_values, max_size=3))


@settings(max_examples=examples(300), deadline=None)
@given(
    cls=st.sampled_from(
        [
            forms.Select,
            forms.SelectMultiple,
            forms.NullBooleanSelect,
            forms.RadioSelect,
            forms.CheckboxSelectMultiple,
        ]
    ),
    choices=choices,
    attrs=st.one_of(st.none(), attrs),
    name=names,
    value=selected,
)
def test_choice_widgets_match_stock(cls, choices, attrs, name, value):
    def run():
        w = cls(attrs) if cls is forms.NullBooleanSelect else cls(attrs, choices)
        return w.render(name, value)

    fast = outcome(run)
    with stock():
        slow = outcome(run)
    assert fast == slow


@settings(max_examples=examples(200), deadline=None)
@given(attrs=st.one_of(st.none(), attrs), name=names, value=values)
def test_textarea_matches_stock(attrs, name, value):
    def run():
        return forms.Textarea(attrs).render(name, value)

    fast = outcome(run)
    with stock():
        slow = outcome(run)
    assert fast == slow
