"""Startup self-test: render a fixed set of cases with each fast path on, then
with it off, and switch off every feature whose output differs.

This is the safety net for Django changing behaviour that the fast paths copy
(variable lookup, `stringformat`, `numberformat`, ...) without changing a
template file, e.g. in a patch release. It only proves the cases below; the
template-source check in `widgets.enable()` and the unit tests cover the rest.

It runs once per process, once all apps are loaded: from `install()` when the
app registry is ready, otherwise from `AppConfig.ready()`. Django's code can't
change inside a running process, so later re-installs (settings changes, tests)
re-apply the stored results instead of rendering again. It flips module-level
switches, so it must run before requests are served, never concurrently with
renders.
"""

import datetime
from decimal import Decimal
from typing import Any

from django.apps import apps

from . import conf, dates, escaping, numbers, row_links, text, widgets

# feature -> None (passed, or off for another reason so not tested), or a
# description of the first differing case. Kept for the life of the process.
results = {}


def run(features):
    """Compare each of `features` with stock; disable those that differ."""
    for feature in features:
        # Switched off by an earlier run: switch it back on to test it again.
        if results.pop(feature, None) is not None:
            _enable(feature)
    checks = {
        "WIDGETS": _widget_cases,
        "DATES": _date_cases,
        "NUMBERS": _number_cases,
        "ESCAPING": _escaping_cases,
        "TEXT": _text_cases,
        "ROW_LINKS": _row_link_cases,
    }
    switches = {
        "WIDGETS": _widgets_switch,
        "DATES": _module_switch(dates),
        "NUMBERS": _module_switch(numbers),
        "ESCAPING": _module_switch(escaping),
        "TEXT": _module_switch(text),
        "ROW_LINKS": _module_switch(row_links),
    }
    for feature in conf.FEATURES:
        if feature not in features:
            continue
        if not switches[feature]():
            results[feature] = None
            continue
        failure = _first_difference(checks[feature]())
        results[feature] = failure
        if failure is not None:
            _disable(feature, failure)
    return dict(results)


def reapply():
    """After a re-install: switch off again what an earlier run found."""
    for feature, failure in results.items():
        if failure is not None:
            _disable(feature, failure)


def _first_difference(cases):
    # Every switch off for the stock side: a stock form render calls
    # Widget.render and number_format, which must be stock too.
    for label, fn in cases:
        fast = _outcome(fn)
        saved = _all_off()
        try:
            expected = _outcome(fn)
        finally:
            _restore(saved)
        if fast != expected:
            return f"{label}: fast {fast[1]!r} != stock {expected[1]!r}"[:500]
    return None


_MODULES = {
    "DATES": dates,
    "NUMBERS": numbers,
    "ESCAPING": escaping,
    "TEXT": text,
    "ROW_LINKS": row_links,
}


def _disable(feature, failure):
    reason = f"startup self-test differed from stock ({failure})"
    if feature == "WIDGETS":
        widgets.disable()
        widgets.disabled_reason = reason
    else:
        _MODULES[feature]._ON = False


def _enable(feature):
    if feature == "WIDGETS":
        widgets._ON = True
        widgets.disabled_reason = None
    else:
        _MODULES[feature]._ON = True


def _widgets_switch():
    return widgets._ON


def _module_switch(module):
    return lambda: module._ON


def _all_off():
    saved = (widgets._ON, dates._ON, numbers._ON, escaping._ON, text._ON, row_links._ON)
    widgets._ON = dates._ON = numbers._ON = escaping._ON = text._ON = row_links._ON = False
    return saved


def _restore(saved):
    widgets._ON, dates._ON, numbers._ON, escaping._ON, text._ON, row_links._ON = saved


def _outcome(fn):
    try:
        value = fn()
    except Exception as e:  # noqa: BLE001 - exceptions must match too
        return ("raise", f"{type(e).__name__}: {e}")
    return (type(value).__name__, value)


# --- cases ---------------------------------------------------------------------

_TEXT = "a<b>&\"c'd é"


def _widget_cases():
    from django import forms

    attrs = {"class": "x<y", "maxlength": 10, "required": True, "disabled": False, "data-n": None}
    grouped = [("", "---"), ("G<1>", [(1, "one"), (2, "two & two")]), (3, "three")]

    class Form(forms.Form):
        name = forms.CharField(max_length=20, help_text="Help <b>")
        email = forms.EmailField(required=False, label="E-mail")
        bio = forms.CharField(widget=forms.Textarea)
        kind = forms.ChoiceField(choices=grouped)
        size = forms.ChoiceField(choices=[("s", "S"), ("m", "M")], widget=forms.RadioSelect)
        tags = forms.MultipleChoiceField(
            choices=[("a", "A"), ("b", "B")], widget=forms.CheckboxSelectMultiple, required=False
        )
        agree = forms.BooleanField(required=False)
        when = forms.DateField(required=False)
        secret = forms.CharField(widget=forms.HiddenInput, required=False)

    data = {
        "name": _TEXT,
        "bio": "line\n<two>",
        "kind": "2",
        "size": "m",
        "tags": ["a"],
        "agree": "on",
    }
    cases = [
        ("TextInput", lambda: forms.TextInput(attrs).render("n", _TEXT)),
        ("NumberInput", lambda: forms.NumberInput().render("n", 0)),
        ("PasswordInput", lambda: forms.PasswordInput().render("n", "x")),
        ("HiddenInput", lambda: forms.HiddenInput().render("n", None)),
        ("CheckboxInput", lambda: forms.CheckboxInput().render("n", True)),
        ("DateInput", lambda: forms.DateInput().render("n", datetime.date(2026, 2, 3))),
        ("TimeInput", lambda: forms.TimeInput().render("n", datetime.time(4, 5, 6))),
        (
            "DateTimeInput",
            lambda: forms.DateTimeInput().render("n", datetime.datetime(2026, 2, 3, 4, 5)),
        ),
        ("EmailInput", lambda: forms.EmailInput().render("n", "a@b.c")),
        ("URLInput", lambda: forms.URLInput().render("n", "https://x.test/?a=1&b=<2>")),
        ("SearchInput", lambda: forms.SearchInput().render("n", "q")),
        ("TelInput", lambda: forms.TelInput().render("n", "+1 555")),
        ("ColorInput", lambda: forms.ColorInput().render("n", "#ff0000")),
        (
            "Input",
            lambda: type("RangeInput", (forms.widgets.Input,), {"input_type": "range"})().render(
                "n", 5
            ),
        ),
        ("Textarea", lambda: forms.Textarea(attrs).render("n", "x\n<y>")),
        ("Select", lambda: forms.Select(attrs, choices=grouped).render("n", 2)),
        ("SelectMultiple", lambda: forms.SelectMultiple(choices=grouped).render("n", [1, 3])),
        ("NullBooleanSelect", lambda: forms.NullBooleanSelect().render("n", None)),
        ("RadioSelect", lambda: forms.RadioSelect(choices=grouped).render("n", 3)),
        (
            "CheckboxSelectMultiple",
            lambda: forms.CheckboxSelectMultiple(choices=grouped).render("n", [1]),
        ),
        ("str(form)", lambda: str(Form())),
        ("bound form", lambda: str(Form(data))),
        ("invalid form", lambda: Form({"name": ""}).as_div()),
        ("as_p", lambda: Form(data).as_p()),
        ("as_table", lambda: Form({"name": ""}).as_table()),
        ("as_ul", lambda: Form().as_ul()),
        ("as_field_group", lambda: Form(data)["size"].as_field_group()),
        ("label_tag", lambda: Form()["email"].label_tag(attrs={"class": "c"})),
        ("legend_tag", lambda: Form()["size"].legend_tag()),
        ("empty errors", lambda: str(Form()["name"].errors)),
        ("empty errors as_ul", lambda: Form()["name"].errors.as_ul()),
    ]
    if apps.is_installed("django.contrib.admin"):
        from django.contrib.admin import widgets as admin_widgets

        cases += [
            (
                "AdminDateWidget",
                lambda: admin_widgets.AdminDateWidget().render("d", datetime.date(2026, 2, 3)),
            ),
            (
                "AdminTimeWidget",
                lambda: admin_widgets.AdminTimeWidget().render("t", datetime.time(4, 5)),
            ),
            (
                "AdminSplitDateTime",
                lambda: admin_widgets.AdminSplitDateTime().render(
                    "dt", datetime.datetime(2026, 2, 3, 4, 5)
                ),
            ),
            (
                "AdminRadioSelect",
                lambda: admin_widgets.AdminRadioSelect(choices=grouped).render("r", 1),
            ),
            (
                "FilteredSelectMultiple",
                lambda: admin_widgets.FilteredSelectMultiple(
                    "things", False, choices=grouped
                ).render("f", [1]),
            ),
        ]
    return cases


# Every non-timezone format character (timezone characters always go to stock).
_DATE_CHARS = "aAbBcdDEfFgGhHijlLmMnNoPsStuUwWyYz"


def _date_cases():
    from django.utils import dateformat

    values = [
        datetime.datetime(2026, 1, 2, 0, 5, 9, 1234),
        datetime.datetime(1999, 12, 31, 12, 0),
        datetime.datetime(2024, 2, 29, 23, 59, 59),
        datetime.date(2026, 7, 4),
    ]
    fmt = " ".join(_DATE_CHARS) + r" \Y\-jS"
    cases = []
    for v in values:
        f = fmt if type(v) is datetime.datetime else "dDjlNwzWFmMnbtLoyYEU"
        cases.append((f"dateformat.format({v!r})", lambda v=v, f=f: dateformat.format(v, f)))
    cases.append(
        (
            "dateformat.time_format",
            lambda: dateformat.time_format(datetime.time(13, 7, 2, 50), "aAfgGhHisuP"),
        )
    )
    return cases


def _number_cases():
    from django.utils import formats, numberformat

    values = [0, -7, 1234567, Decimal("1234.5678"), Decimal("-0.001"), 1.5, -2.25, Decimal("1E-12")]
    cases = []
    for v in values:
        for pos in (None, 0, 2):
            cases.append(
                (f"number_format({v!r}, {pos})", lambda v=v, p=pos: formats.number_format(v, p))
            )
            cases.append(
                (
                    f"numberformat.format({v!r}, {pos})",
                    lambda v=v, p=pos: numberformat.format(v, ".", p, 3, ",", force_grouping=False),
                )
            )
            cases += [
                (
                    f"numberformat.format({v!r}, {pos}), groups of {g}",
                    lambda v=v, p=pos, g=g: numberformat.format(v, ".", p, g, ",", True),
                )
                for g in (3, (3, 2, 0))
            ]
    return cases


def _escaping_cases():
    from django.utils import html, safestring
    from django.utils.functional import lazystr

    safe = safestring.SafeString("<i>&amp;</i>")
    values = {"str": _TEXT, "safe": safe, "lazy": lazystr(_TEXT), "int": 1234, "None": None}
    cases = []
    for label, v in values.items():
        cases += [
            (f"{fn.__name__}({label})", lambda fn=fn, v=v: fn(v))
            for fn in (html.escape, html.conditional_escape, safestring.mark_safe)
        ]
        cases.append(
            (f"format_html({label})", lambda v=v: html.format_html("<b {}>{}</b>", safe, v))
        )
    return cases


def _text_cases():
    from django.utils.text import Truncator

    values = ["The quick brown fox", "", "e\u0301e\u0301e\u0301 caf\u00e9"]
    return [
        (f"Truncator({v!r}).chars({n}, {t!r})", lambda v=v, n=n, t=t: Truncator(v).chars(n, t))
        for v in values
        for n in (0, 1, 5, 19, 100)
        for t in (None, "", "...", "[%(truncated_text)s]")
    ]


def _row_link_cases():
    from types import SimpleNamespace

    from django.contrib.admin.views.main import ChangeList
    from django.urls import get_urlconf, include, path, set_urlconf

    def view(request):
        raise NotImplementedError

    class Urls:
        model = [path("<path:object_id>/change/", view, name="app_model_change")]
        urlpatterns = [path("admin/", include(([path("app/model/", include(model))], "admin")))]

    changelist: Any = object.__new__(ChangeList)
    changelist.pk_attname = "id"
    changelist.opts = SimpleNamespace(app_label="app", model_name="model")
    changelist.model_admin = SimpleNamespace(admin_site=SimpleNamespace(name="admin"))

    def link(pk):
        previous = get_urlconf()
        set_urlconf(Urls)  # the project's urls must not be imported this early
        try:
            return changelist.url_for_result(SimpleNamespace(id=pk))
        finally:
            set_urlconf(previous)

    # The first call works the link out and the second uses it.
    return [(f"url_for_result({pk!r})", lambda pk=pk: link(pk)) for pk in (1, 20, 0, -1, "a_b/c")]
