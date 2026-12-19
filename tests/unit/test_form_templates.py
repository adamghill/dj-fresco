"""Select, Textarea, the admin date/time widgets, labels and empty error lists:
byte-identical to stock, on the fast path when they can be, and falling back
whenever a value or template is outside what the fast path can prove."""

import datetime as dt
from decimal import Decimal

import pytest
from django import forms
from django.contrib.admin import widgets as admin_widgets
from django.forms import utils as forms_utils
from django.forms.models import ModelChoiceIteratorValue
from django.test.utils import override_settings
from django.utils.functional import lazy
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext_lazy
from helpers import assert_same_as_stock, count_template_renders, stock
from test_widgets import _templates_setting, assert_falls_back

import dj_fresco
from dj_fresco import widgets as fast_widgets
from testapp.models import Category


def assert_fast(fn):
    """Identical to stock, and no template went through the engine."""
    out = assert_same_as_stock(fn)
    with count_template_renders() as calls:
        fn()
    assert calls == [], calls
    return out


_LAYOUT = {
    fast_widgets.FORM_DIV,
    fast_widgets.FORM_P,
    fast_widgets.FORM_TABLE,
    fast_widgets.FORM_UL,
    fast_widgets.FIELD,
    fast_widgets.LABEL,
    fast_widgets.RADIO,
    fast_widgets.CHECKBOX_SELECT,
}


def assert_covered_fast(fn):
    """Identical to stock, and div.html/field.html/label.html and the radio and
    checkbox lists stayed off the engine. (The test forms also hold widgets
    and non-empty error lists that still render through templates.)"""
    out = assert_same_as_stock(fn)
    with count_template_renders() as calls:
        fn()
    covered = [c for c in calls if c in _LAYOUT]
    assert covered == [], covered
    return out


class FalsyCallable:
    """Falsy as an object, but the template engine calls it: "X"."""

    def __bool__(self):
        return False

    def __call__(self):
        return "X"


class CallableReturningEmpty:
    """Truthy as an object, but the template engine calls it: ""."""

    def __call__(self):
        return ""

    def __str__(self):
        return "cb"


class RaisingStr:
    def __str__(self):
        raise TypeError("no str")


# --- Select ---------------------------------------------------------------------

FLAT = [
    ("", "---"),
    (1, "One"),
    ("b", "B <&>\"'"),
    (None, "none"),
    (Decimal("1.50"), mark_safe("<i>safe</i>")),
    (True, gettext_lazy("Yes")),
    ("lz", lazy(lambda: mark_safe("<b>lazy safe</b>"), SafeString)()),
    ("ls", lazy(lambda: "<lazy & plain>", str)()),
    (2.5, "float"),
]
GROUPED = [
    ("", "---"),
    ("G <&>", [(1, "a"), (2, "b")]),
    (gettext_lazy("Live"), [("x", "X"), (None, "group none")]),
    ("", [("e", "empty group name")]),
    (mark_safe("<s>"), []),
    ("solo", "not a group"),
]
CHOICES = {"flat": FLAT, "grouped": GROUPED, "empty": []}
VALUES = [None, "", 1, "1", "b", "x", ["1", "b", "x"], [None]]


@pytest.mark.parametrize("choices", CHOICES, ids=str)
@pytest.mark.parametrize("value", VALUES, ids=repr)
@pytest.mark.parametrize(
    "factory",
    [
        forms.Select,
        forms.SelectMultiple,
        lambda attrs=None, choices=(): admin_widgets.FilteredSelectMultiple(
            "Things <&>", False, attrs, choices
        ),
    ],
    ids=["Select", "SelectMultiple", "FilteredSelectMultiple"],
)
@pytest.mark.parametrize("attrs", [None, {"id": "id_s", "class": "c", "disabled": True}])
def test_select_identical_and_fast(factory, choices, value, attrs):
    assert_fast(lambda: factory(attrs, CHOICES[choices]).render("s <&>", value))


@pytest.mark.parametrize("value", [None, True, False, "unknown", "2"])
def test_null_boolean_select(value):
    assert_fast(lambda: forms.NullBooleanSelect().render("n", value))


def test_model_choice_fields_identical_and_fast():
    class F(forms.Form):
        one = forms.ModelChoiceField(Category.objects.order_by("pk"))
        many = forms.ModelMultipleChoiceField(Category.objects.order_by("pk"))
        by_name = forms.ModelChoiceField(Category.objects.order_by("pk"), to_field_name="name")

    first = Category.objects.order_by("pk").first()
    form = F(initial={"one": first.pk, "many": [first.pk], "by_name": first.name})
    for name in ("one", "many", "by_name"):
        out = assert_fast(lambda name=name: str(form[name].as_widget()))
        assert "selected" in out[1]


def test_model_choice_iterator_value_that_fails_to_format():
    """stringformat swallows ValueError/TypeError from "%s" % value and prints "".
    (Stock optgroups() str()s every value first, so only a custom one gets here.)"""

    class W(forms.Select):
        def optgroups(self, name, value, attrs=None):
            v = ModelChoiceIteratorValue(RaisingStr(), None)
            return [(None, [self.create_option(name, v, "label", False, 0)], 0)]

    out = assert_same_as_stock(lambda: W().render("s", None))
    assert 'value=""' in out[1]


def test_model_choice_iterator_value_in_an_input():
    """`{% if widget.value != None %}` calls ModelChoiceIteratorValue.__eq__:
    over a None value it compares equal to None. (Stock format_value() str()s
    every value, so only a custom one passes it through.)"""

    class W(forms.TextInput):
        def format_value(self, value):
            return value

    out = assert_fast(lambda: W().render("t", ModelChoiceIteratorValue(None, None)))
    assert "value=" not in out[1]
    assert_same_as_stock(lambda: W().render("t", ModelChoiceIteratorValue(5, None)))


def test_select_custom_option_template_falls_back():
    class CustomOptions(forms.Select):
        option_template_name = "testapp/custom_option.html"

    out = assert_falls_back(lambda: CustomOptions(choices=FLAT).render("s", 1))
    assert "<custom-option" in out[1]


@override_settings(USE_THOUSAND_SEPARATOR=True)
def test_select_non_string_labels_fall_back():
    # `{{ widget.label }}` localizes numbers: 1,000.
    out = assert_falls_back(lambda: forms.Select(choices=[(1, 1000)]).render("s", 1))
    assert "1,000" in out[1]


@override_settings(USE_THOUSAND_SEPARATOR=True)
def test_select_non_string_group_names_fall_back():
    out = assert_falls_back(lambda: forms.Select(choices=[(2024, [(1, "a")])]).render("s", 1))
    assert 'label="2,024"' in out[1]


def test_select_callable_group_name_falls_back():
    """The template engine calls a callable group name before `{% if %}`."""
    out = assert_falls_back(
        lambda: forms.Select(choices=[(FalsyCallable(), [(1, "a")])]).render("s", 1)
    )
    assert '<optgroup label="X">' in out[1]


def test_select_option_dict_subclass_falls_back():
    class Opt(dict):
        pass

    class W(forms.Select):
        def create_option(self, *args, **kwargs):
            return Opt(super().create_option(*args, **kwargs))

    assert_falls_back(lambda: W(choices=FLAT).render("s", 1))


def test_select_option_attrs_items_key_falls_back():
    class W(forms.Select):
        def create_option(self, *args, **kwargs):
            option = super().create_option(*args, **kwargs)
            option["attrs"]["items"] = [("k", "v")]
            return option

    assert_falls_back(lambda: W(choices=FLAT).render("s", 1))


def test_select_optgroups_as_lists_fall_back():
    class W(forms.Select):
        def optgroups(self, *args, **kwargs):
            return [list(g) for g in super().optgroups(*args, **kwargs)]

    assert_falls_back(lambda: W(choices=GROUPED).render("s", 1))


# --- Textarea -------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        "x <&>\"'",
        mark_safe("<b>safe</b>"),
        "  padded \n\n",
        "\n",
        0,
        12,
        gettext_lazy("Yes"),
    ],
    ids=repr,
)
@pytest.mark.parametrize("attrs", [None, {"rows": 3, "cols": 4, "required": True, "x": False}])
def test_textarea_identical_and_fast(value, attrs):
    assert_fast(lambda: forms.Textarea(attrs).render("t", value))


def test_textarea_non_string_value_falls_back():
    class W(forms.Textarea):
        def format_value(self, value):
            return gettext_lazy("<lazy>")

    out = assert_falls_back(lambda: W().render("t", "x"))
    assert "&lt;lazy&gt;" in out[1]


# --- admin date / time / split date-time -----------------------------------------

ADMIN_VALUES = [
    None,
    "",
    "garbage <&>",
    dt.date(2026, 3, 8),
    dt.datetime(2026, 3, 8, 7, 30, 15),
    dt.time(23, 5),
]


@pytest.mark.parametrize(
    ("cls", "value"),
    [
        *((admin_widgets.AdminDateWidget, v) for v in ADMIN_VALUES),
        *((admin_widgets.AdminTimeWidget, v) for v in ADMIN_VALUES),
        *(
            (admin_widgets.AdminSplitDateTime, v)
            for v in (None, dt.datetime(2026, 3, 8, 7, 30, 15), ["2026-01-01", "<&>"], [])
        ),
    ],
    ids=repr,
)
@pytest.mark.parametrize("attrs", [None, {"id": "id_d"}, {"id": "", "class": "x"}])
@pytest.mark.parametrize("lang", ["en", "de"])
def test_admin_date_time_widgets_identical_and_fast(cls, value, attrs, lang):
    from django.utils import translation

    with translation.override(lang):
        assert_fast(lambda: cls(attrs).render("d", value))


def test_split_datetime_with_other_subwidget_template_falls_back():
    class CustomDate(forms.DateInput):
        template_name = "testapp/custom_date.html"

    class W(admin_widgets.AdminSplitDateTime):
        def __init__(self, attrs=None):
            forms.MultiWidget.__init__(self, [CustomDate, forms.TimeInput], attrs)

    out = assert_falls_back(lambda: W({"id": "id_d"}).render("d", dt.datetime(2026, 3, 8, 7, 30)))
    assert "<custom-date" in out[1]


@pytest.mark.skipif(
    fast_widgets._EXPECTED.get(fast_widgets.ADMIN_SPLIT) != fast_widgets.ADMIN_SPLIT_SOURCE,
    reason="Django 5.2's split_datetime.html has no <label for=...>",
)
def test_split_datetime_callable_id_falls_back():
    """`{% if widget.attrs.id %}` calls the id: truthy object, falsy result."""
    out = assert_falls_back(
        lambda: admin_widgets.AdminSplitDateTime({"id": CallableReturningEmpty()}).render("d", None)
    )
    assert "<label >" in out[1]


# --- labels -----------------------------------------------------------------------


class LabelForm(forms.Form):
    required_css_class = "req"

    plain = forms.CharField(label="Name <&>")
    lazy = forms.CharField(label=gettext_lazy("name"), required=False)
    punct = forms.CharField(label="Why?")
    safe = forms.CharField(label=mark_safe("<b>Bold</b>"))
    padded = forms.CharField(label="  padded  ", label_suffix="")
    split = forms.SplitDateTimeField()
    choice = forms.ChoiceField(choices=[(1, "a")], widget=forms.RadioSelect)


@pytest.mark.parametrize("auto_id", ["id_%s", False, "%s"])
@pytest.mark.parametrize("label_suffix", [None, "", " ->", mark_safe("&rarr;")])
def test_label_tag_identical_and_fast(auto_id, label_suffix):
    kwargs = {"auto_id": auto_id}
    if label_suffix is not None:
        kwargs["label_suffix"] = label_suffix
    form = LabelForm(**kwargs)
    for name in LabelForm.base_fields:
        bf = form[name]
        assert_fast(bf.label_tag)
        assert_fast(lambda bf=bf: bf.label_tag(attrs={"class": "x", "data-n": 1}))
        assert_fast(lambda bf=bf: bf.label_tag(contents=mark_safe("<i>c</i>"), tag="span"))
        assert_fast(bf.legend_tag)


def test_label_callable_use_tag_falls_back():
    form = LabelForm()
    context = {
        "field": None,
        "label": "L",
        "attrs": {},
        "use_tag": CallableReturningEmpty(),
        "tag": "label",
    }
    out = assert_falls_back(lambda: form.render(fast_widgets.LABEL, context))
    assert out[1] == "L"


# --- error lists ------------------------------------------------------------------


@pytest.mark.parametrize(
    "render",
    [
        str,
        lambda e: e.as_ul(),
        lambda e: e.__html__(),
        lambda e: e.render(),
        lambda e: e.render(e.template_name_ul),
    ],
    ids=["str", "as_ul", "__html__", "render", "render-ul"],
)
def test_empty_error_list_identical_and_fast(render):
    assert_fast(lambda: render(forms_utils.ErrorList()))
    assert_fast(lambda: render(forms_utils.ErrorList(error_class="nonfield", field_id="id_x")))


def test_non_empty_error_list_is_stock():
    out = assert_falls_back(
        lambda: str(forms_utils.ErrorList(["a <b>", mark_safe("<i>")], field_id="f"))
    )
    assert "&lt;b&gt;" in out[1]


def test_error_list_subclass_falls_back():
    class AlwaysErrors(forms_utils.ErrorList):
        def __len__(self):
            return 1

    out = assert_falls_back(lambda: str(AlwaysErrors()))
    assert "errorlist" in out[1]


def test_form_errors_in_bound_form():
    form = LabelForm(data={"plain": "x"})
    for name in LabelForm.base_fields:
        assert_same_as_stock(lambda name=name: str(form[name].errors))
    assert_fast(lambda: str(form["plain"].errors))


# --- template overrides and install/uninstall ---------------------------------------


@pytest.mark.parametrize(
    ("path", "fn"),
    [
        ("django/forms/widgets/select.html", lambda: forms.Select(choices=FLAT).render("s", 1)),
        (
            "django/forms/widgets/select_option.html",
            lambda: forms.Select(choices=FLAT).render("s", 1),
        ),
        ("django/forms/widgets/textarea.html", lambda: forms.Textarea().render("t", "v")),
        ("admin/widgets/date.html", lambda: admin_widgets.AdminDateWidget().render("d", None)),
        (
            "admin/widgets/split_datetime.html",
            lambda: admin_widgets.AdminSplitDateTime().render("d", None),
        ),
        (
            "django/forms/widgets/time.html",
            lambda: admin_widgets.AdminSplitDateTime().render("d", None),
        ),
        ("django/forms/label.html", lambda: LabelForm()["plain"].label_tag()),
        ("django/forms/attrs.html", lambda: LabelForm()["plain"].label_tag()),
        (
            "django/forms/errors/list/ul.html",
            lambda: str(forms_utils.ErrorList(renderer=_renderer())),
        ),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_project_override_falls_back(tmp_path, path, fn):
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    target.write_text("OVERRIDDEN")
    with _templates_setting(tmp_path), override_settings(INSTALLED_APPS=_APPS):
        LabelForm.default_renderer = _renderer()
        try:
            out = assert_falls_back(fn)
        finally:
            del LabelForm.default_renderer
    assert "OVERRIDDEN" in out[1]


# TemplatesSetting finds the bundled form templates only with django.forms installed.
_APPS = [
    "django.contrib.admin",
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.forms",
    "dj_fresco",
    "testapp",
]


def _renderer():
    from django.forms.renderers import TemplatesSetting

    return TemplatesSetting()


def test_uninstall_restores_renderable_mixin():
    mixin = forms_utils.RenderableMixin
    assert mixin.__dict__["__str__"] is fast_widgets.renderable_render
    with stock():
        for attr in ("render", "__str__", "__html__"):
            assert mixin.__dict__[attr] is fast_widgets._STOCK_RENDERABLE_RENDER
    assert dj_fresco.is_installed()


# --- RadioSelect / CheckboxSelectMultiple -----------------------------------------

MULTI_CHOICES = {"flat": FLAT, "grouped": GROUPED, "empty": []}


@pytest.mark.parametrize("choices", MULTI_CHOICES, ids=str)
@pytest.mark.parametrize("value", [None, "", 1, "b", ["1", "b", "x"]], ids=repr)
@pytest.mark.parametrize(
    "cls",
    [forms.RadioSelect, forms.CheckboxSelectMultiple, admin_widgets.AdminRadioSelect],
    ids=lambda c: c.__name__,
)
@pytest.mark.parametrize(
    "attrs",
    [None, {"id": "id_r", "class": "c <&>", "required": True}, {"id": "", "class": ""}],
)
def test_multiple_input_identical_and_fast(cls, choices, value, attrs):
    assert_fast(lambda: cls(attrs, MULTI_CHOICES[choices]).render("r <&>", value))


def test_model_choice_radio_identical_and_fast():
    class F(forms.Form):
        one = forms.ModelChoiceField(Category.objects.order_by("pk"), widget=forms.RadioSelect)
        many = forms.ModelMultipleChoiceField(
            Category.objects.order_by("pk"), widget=forms.CheckboxSelectMultiple
        )

    first = Category.objects.order_by("pk").first()
    form = F(initial={"one": first.pk, "many": [first.pk]})
    for name in ("one", "many"):
        out = assert_fast(lambda name=name: str(form[name]))
        assert "checked" in out[1]


def test_multiple_input_custom_option_template_falls_back():
    class W(forms.RadioSelect):
        option_template_name = "testapp/custom_option.html"

    out = assert_falls_back(lambda: W(choices=FLAT).render("r", 1))
    assert "<custom-option" in out[1]


def test_multiple_input_non_string_id_falls_back():
    out = assert_falls_back(lambda: forms.RadioSelect({"id": 5}, FLAT).render("r", 1))
    assert '<div id="5">' in out[1]


def test_multiple_input_callable_wrap_label_falls_back():
    """`{% if widget.wrap_label %}` calls a callable: falsy result, no <label>."""

    class W(forms.RadioSelect):
        def create_option(self, *args, **kwargs):
            option = super().create_option(*args, **kwargs)
            option["wrap_label"] = CallableReturningEmpty()
            return option

    out = assert_falls_back(lambda: W(choices=[(1, "One")]).render("r", 1))
    assert "<label" not in out[1]


class RaisingEq:
    def __eq__(self, other):
        raise ValueError("no comparing")

    __hash__ = object.__hash__


def test_model_choice_iterator_value_comparison_error_in_an_input():
    """The smartif `!=` turns an exception into False: no value attribute."""

    class W(forms.TextInput):
        def format_value(self, value):
            return value

    out = assert_fast(lambda: W().render("t", ModelChoiceIteratorValue(RaisingEq(), None)))
    assert "value=" not in out[1]


# --- form layout: div.html + field.html ---------------------------------------------


class LayoutForm(forms.Form):
    required_css_class = "req"
    error_css_class = "err"

    name = forms.CharField(help_text="Your <b>name</b>", max_length=5)
    lazy_help = forms.CharField(help_text=gettext_lazy("Yes"), required=False)
    safe_help = forms.CharField(help_text=mark_safe("<i>safe</i>"), required=False)
    no_label = forms.CharField(label="", required=False)
    pick = forms.ChoiceField(choices=[(1, "a"), (2, "b")], widget=forms.RadioSelect, help_text="h")
    many = forms.MultipleChoiceField(
        choices=[(1, "a"), (2, "b")], widget=forms.CheckboxSelectMultiple, required=False
    )
    when = forms.SplitDateTimeField(required=False)
    secret = forms.CharField(widget=forms.HiddenInput, required=False)
    token = forms.CharField(widget=forms.HiddenInput)
    shown = forms.CharField(required=False, show_hidden_initial=True)

    def clean(self):
        raise forms.ValidationError("whole form <bad>")


class OnlyHidden(forms.Form):
    a = forms.CharField(widget=forms.HiddenInput)


class Empty(forms.Form):
    pass


FORMS = {
    "unbound": lambda: LayoutForm(),
    "unbound-no-auto-id": lambda: LayoutForm(auto_id=False),
    "bound-invalid": lambda: LayoutForm(data={"name": "toolong", "pick": "9", "when_0": "x"}),
    "bound-valid-but-clean-fails": lambda: LayoutForm(
        data={"name": "ok", "pick": "1", "token": "t"}
    ),
    "prefixed": lambda: LayoutForm(prefix="p <&>", initial={"name": "<n>"}),
    "only-hidden": lambda: OnlyHidden(),
    "only-hidden-invalid": lambda: OnlyHidden(data={}),
    "empty": lambda: Empty(),
}


@pytest.mark.parametrize("make", FORMS.values(), ids=FORMS.keys())
@pytest.mark.parametrize(
    "render",
    [
        str,
        lambda f: f.as_div(),
        lambda f: f.render(),
        lambda f: f.__html__(),
        lambda f: f.as_p(),
        lambda f: f.as_table(),
        lambda f: f.as_ul(),
    ],
    ids=["str", "as_div", "render", "__html__", "as_p", "as_table", "as_ul"],
)
def test_form_layout_identical_and_fast(make, render):
    assert_covered_fast(lambda: render(make()))


@pytest.mark.parametrize("name", list(LayoutForm.base_fields))
def test_as_field_group_identical_and_fast(name):
    for make in (FORMS["unbound"], FORMS["bound-invalid"], FORMS["unbound-no-auto-id"]):
        assert_covered_fast(lambda make=make: make()[name].as_field_group())


def test_form_in_a_template_identical_and_fast():
    from django.template import engines

    t = engines["django"].from_string(
        "<form>{{ form }}</form>{{ form.name.as_field_group }}"
        "{{ form.as_p }}<table>{{ form.as_table }}</table><ul>{{ form.as_ul }}</ul>"
    )
    assert_covered_fast(lambda: t.render({"form": FORMS["bound-invalid"]()}))


def test_custom_field_template_falls_back():
    class F(forms.Form):
        name = forms.CharField(template_name="testapp/custom_date.html")

    out = assert_falls_back(lambda: str(F()))
    assert "<custom-date" in out[1]


class ItemBoundField(forms.BoundField):
    """Answers `field.<name>` lookups by key, as the template engine tries first."""

    def __getitem__(self, key):
        if isinstance(key, str):
            return f"[{key}]"
        return super().__getitem__(key)


class ItemField(forms.CharField):
    def get_bound_field(self, form, field_name):
        return ItemBoundField(form, self, field_name)


@pytest.mark.parametrize(
    "fn",
    [lambda f: str(f), lambda f: f["name"].as_field_group()],
    ids=["div", "field"],
)
def test_bound_field_subclass_falls_back(fn):
    class F(forms.Form):
        name = ItemField()

    out = assert_falls_back(lambda: fn(F()))
    assert "[" in out[1]


def test_callable_form_errors_fall_back():
    class F(LayoutForm):
        def get_context(self):
            context = super().get_context()
            context["errors"] = lambda: "called <&>"
            return context

    out = assert_falls_back(lambda: str(F()))
    assert "called &lt;&amp;&gt;" in out[1]


class CallableFieldErrors(LayoutForm):
    """`{% for field, errors in fields %}{{ errors }}` calls a callable."""

    def get_context(self):
        context = super().get_context()
        context["fields"] = [(bf, lambda: "called <&>") for bf, _ in context["fields"]]
        return context


@pytest.mark.parametrize("method", ["as_p", "as_table", "as_ul"])
def test_callable_field_errors_fall_back(method):
    out = assert_falls_back(lambda: getattr(CallableFieldErrors(), method)())
    assert "called &lt;&amp;&gt;" in out[1]


def test_callable_field_errors_unused_by_div_stay_fast():
    # div.html never prints the per-field errors, so it doesn't call them.
    assert_covered_fast(lambda: CallableFieldErrors().as_div())


def test_silent_variable_failure_prints_nothing():
    from django.core.exceptions import ObjectDoesNotExist

    class F(forms.Form):
        name = forms.CharField()

        @property
        def required_css_class(self):
            raise ObjectDoesNotExist("silent in templates")

    out = assert_covered_fast(lambda: str(F()))
    assert "<div>" in out[1]


def test_alters_data_and_do_not_call_in_templates():
    class Help:
        do_not_call_in_templates = True

        def __call__(self):
            raise AssertionError("not called")

        def __str__(self):
            return "help <i>"

    def css_classes():
        raise AssertionError("not called")

    css_classes.alters_data = True

    def make():
        form = LayoutForm()
        form["name"].css_classes = css_classes
        form["name"].help_text = Help()
        return form

    out = assert_covered_fast(lambda: str(make()))
    assert "help <i>" in out[1]


def test_form_layout_override_falls_back(tmp_path):
    for path, fn in [
        ("django/forms/div.html", lambda: str(LayoutForm())),
        ("django/forms/p.html", lambda: LayoutForm().as_p()),
        ("django/forms/table.html", lambda: LayoutForm().as_table()),
        ("django/forms/ul.html", lambda: LayoutForm().as_ul()),
        ("django/forms/field.html", lambda: LayoutForm()["name"].as_field_group()),
        ("django/forms/widgets/input_option.html", lambda: str(LayoutForm()["pick"])),
    ]:
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("OVERRIDDEN")
        with _templates_setting(tmp_path), override_settings(INSTALLED_APPS=_APPS):
            LayoutForm.default_renderer = _renderer()
            try:
                out = assert_falls_back(fn)
            finally:
                del LayoutForm.default_renderer
        assert "OVERRIDDEN" in out[1]
        target.unlink()
