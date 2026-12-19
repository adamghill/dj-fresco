"""Widget fast path: byte-identical to stock, and falls back whenever it can't prove it."""

import datetime as dt
from decimal import Decimal

import pytest
from django import forms
from django.forms import renderers
from django.forms import widgets as widgets_mod
from django.template import base as template_base
from django.test.utils import override_settings
from django.utils.functional import lazy
from django.utils.safestring import SafeString, mark_safe
from django.utils.translation import gettext_lazy, override
from helpers import assert_same_as_stock, count_template_renders, stock

from dj_fresco import widgets as fast_widgets

INPUT_WIDGETS = [
    forms.TextInput,
    forms.NumberInput,
    forms.EmailInput,
    forms.URLInput,
    forms.ColorInput,
    forms.SearchInput,
    forms.TelInput,
    forms.PasswordInput,
    forms.HiddenInput,
    forms.DateInput,
    forms.DateTimeInput,
    forms.TimeInput,
    forms.CheckboxInput,
]

VALUES = [
    None,
    "",
    "plain",
    "<b>&'\"",
    mark_safe("<i>safe</i>"),
    0,
    12,
    -3.5,
    Decimal("1234.50"),
    True,
    False,
    dt.date(2026, 3, 8),
    dt.datetime(2026, 3, 8, 7, 30, 15),
    dt.time(7, 30),
]

ATTRS = [
    None,
    {},
    {"class": "vTextField", "maxlength": 100},
    {"id": "id_x", "required": True, "disabled": False, "placeholder": 'a < b & "c"'},
    {"aria-label": mark_safe("Select <b>this</b>"), "data-n": 1.5, "data-d": Decimal("2.0")},
    {"data-none": None, "autofocus": True, "type": "search"},
    {"title": gettext_lazy("Date:"), "data-lazy": lazy(lambda: "<&\"'>", str)()},
    {"data-lazy-safe": lazy(lambda: mark_safe("<b>"), SafeString)()},
    {mark_safe("data-<safe>"): "v", "data-<unsafe>": "v"},
]


def render_both(widget_factory, name, value, attrs=None, renderer=None):
    """Render with a fresh widget per side; assert identical; return the output."""
    return assert_same_as_stock(lambda: widget_factory().render(name, value, attrs, renderer))


@pytest.mark.parametrize("cls", INPUT_WIDGETS, ids=lambda c: c.__name__)
@pytest.mark.parametrize("init_attrs", ATTRS, ids=range(len(ATTRS)))
def test_input_widgets_identical_and_fast(cls, init_attrs):
    for value in VALUES:
        render_both(lambda: cls(init_attrs), "f<ld>", value, {"id": "id_f"})
    with count_template_renders() as calls:
        cls(init_attrs).render("f", "v")
    assert calls == []


def test_admin_action_checkbox_is_fast():
    from django.contrib.admin.helpers import ACTION_CHECKBOX_NAME
    from django.utils.html import format_html

    attrs = {"class": "action-select", "aria-label": format_html("Select {}", "<x>")}
    out = render_both(
        lambda: forms.CheckboxInput(attrs, lambda v: False), ACTION_CHECKBOX_NAME, "7"
    )
    assert out[0] is SafeString
    with count_template_renders() as calls:
        forms.CheckboxInput(attrs, lambda v: False).render(ACTION_CHECKBOX_NAME, "7")
    assert calls == []


def test_checkbox_check_test_and_values():
    for value in [True, False, None, "", "on", 0, 1, "false"]:
        render_both(forms.CheckboxInput, "c", value)
        render_both(lambda: forms.CheckboxInput(check_test=lambda v: v == "on"), "c", value)


def test_localized_number_input():
    w = forms.NumberInput()
    w.is_localized = True
    with override("de"), override_settings(USE_THOUSAND_SEPARATOR=True):
        assert_same_as_stock(lambda: w.render("n", Decimal("12345.678")))


def test_password_render_value():
    render_both(lambda: forms.PasswordInput(render_value=True), "p", "secret")
    render_both(forms.PasswordInput, "p", "secret")


def test_whole_form_identical():
    class F(forms.Form):
        name = forms.CharField(max_length=10, help_text="<b>help</b>")
        n = forms.IntegerField(min_value=0)
        price = forms.DecimalField(max_digits=6, decimal_places=2, localize=True)
        when = forms.DateTimeField()
        ok = forms.BooleanField(required=False)
        email = forms.EmailField(disabled=True)
        hidden = forms.CharField(widget=forms.HiddenInput)
        pick = forms.ChoiceField(choices=[("a", "A"), ("b", "B")])

    data = {"name": "x" * 20, "n": "-1", "price": "1.234", "when": "nope", "ok": "on"}
    assert_same_as_stock(lambda: str(F(data)))
    assert_same_as_stock(lambda: str(F(initial={"name": "<i>", "when": dt.datetime(2026, 1, 2)})))
    assert_same_as_stock(lambda: F(data).as_p() + F().as_table() + F().as_ul())


# --- fallbacks: same output, and the fast path really stepped aside ---------------


def assert_falls_back(fn, expect_templates=True):
    out = assert_same_as_stock(fn)
    with count_template_renders() as calls:
        fn()
    assert bool(calls) == expect_templates, calls
    return out


def test_subclass_with_other_template_falls_back(tmp_path):
    (tmp_path / "custom_input.html").write_text('<x name="{{ widget.name }}">\n')
    with override_settings(
        FORM_RENDERER="django.forms.renderers.TemplatesSetting",
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "DIRS": [tmp_path],
                "APP_DIRS": True,
            }
        ],
        INSTALLED_APPS=["django.forms", "dj_fresco", "testapp"],
    ):

        class Custom(forms.TextInput):
            template_name = "custom_input.html"

        out = assert_falls_back(lambda: Custom().render("n", "v"))
        assert out[1] == '<x name="n">'


def test_subclass_overriding_get_context_still_identical():
    class Extra(forms.TextInput):
        def get_context(self, name, value, attrs):
            ctx = super().get_context(name, value, attrs)
            ctx["widget"]["attrs"]["data-extra"] = "<1>"
            return ctx

    out = assert_same_as_stock(lambda: Extra().render("n", "v"))
    assert "data-extra" in out[1]
    with count_template_renders() as calls:
        Extra().render("n", "v")
    assert calls == []  # the context is still one the fast path renders exactly


def test_context_with_extra_top_level_keys_falls_back():
    class Shadow(forms.TextInput):
        def get_context(self, name, value, attrs):
            ctx = super().get_context(name, value, attrs)
            ctx["False"] = 1  # changes what `value is not False` means in attrs.html
            return ctx

    assert_falls_back(lambda: Shadow({"a": False, "b": 1}).render("n", "v"))


def test_subclass_overriding__render_falls_back():
    class R(forms.TextInput):
        def _render(self, template_name, context, renderer=None):
            return "custom:" + super()._render(template_name, context, renderer)

    out = assert_same_as_stock(lambda: R().render("n", "v"))
    assert out[1].startswith("custom:")


@pytest.mark.parametrize("items", [[("a", "b")], "x", "ab", 1, None, True])
def test_attrs_items_key_falls_back(items):
    # `widget.attrs.items` resolves attrs["items"] before dict.items in the template.
    assert_same_as_stock(lambda: forms.TextInput({"items": items, "c": "d"}).render("n", "v"))


@pytest.mark.parametrize(
    "value",
    [
        lambda: "called",  # template variables are called
        ["a", "b"],
        ("t", 1),
        object(),
        b"bytes",
        1 + 2j,
    ],
    ids=["callable", "list", "tuple", "object", "bytes", "complex"],
)
def test_unhandled_attr_values_fall_back(value):
    assert_falls_back(lambda: forms.TextInput({"data-x": value}).render("n", "v"))


def test_non_str_attr_names_fall_back():
    assert_falls_back(lambda: forms.TextInput({1: "x"}).render("n", "v"))
    assert_falls_back(lambda: forms.TextInput({gettext_lazy("Date:"): "x"}).render("n", "v"))


def test_non_str_widget_name_falls_back():
    assert_falls_back(lambda: forms.TextInput().render(12345, "v"))


def test_str_subclass_value_falls_back():
    class S(str):
        def __str__(self):
            return "other"

    assert_falls_back(lambda: forms.TextInput({"x": S("a")}).render("n", "v"))


def test_jinja2_renderer_falls_back():
    pytest.importorskip("jinja2")
    r = renderers.Jinja2()
    # Jinja2 escapes ' as &#39; (Django: &#x27;): only the real Jinja2 template gets that right.
    out = assert_same_as_stock(lambda: forms.TextInput({"x": "'"}).render("n", "v", renderer=r))
    assert "&#39;" in out[1]


def test_custom_renderer_subclass_falls_back():
    class MyRenderer(renderers.DjangoTemplates):
        pass

    assert_falls_back(lambda: forms.TextInput().render("n", "v", renderer=MyRenderer()))


def test_renderer_with_instance_override_falls_back():
    r = renderers.DjangoTemplates()
    r.render = lambda template_name, context, request=None: "patched"
    assert (
        assert_same_as_stock(lambda: forms.TextInput().render("n", "v", renderer=r))[1] == "patched"
    )


def _templates_setting(tmp_path, **options):
    return override_settings(
        FORM_RENDERER="django.forms.renderers.TemplatesSetting",
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "DIRS": [tmp_path],
                "APP_DIRS": True,
                "OPTIONS": options,
            }
        ],
        INSTALLED_APPS=["django.forms", "dj_fresco", "testapp"],
    )


def test_templates_setting_stock_is_fast(tmp_path):
    with _templates_setting(tmp_path):
        render_both(forms.CheckboxInput, "c", True)
        with count_template_renders() as calls:
            forms.CheckboxInput().render("c", True)
        assert calls == []


@pytest.mark.parametrize(
    "path",
    [
        "django/forms/widgets/attrs.html",
        "django/forms/widgets/input.html",
        "django/forms/widgets/checkbox.html",
    ],
)
def test_project_override_of_any_template_in_the_chain_falls_back(tmp_path, path):
    target = tmp_path / path
    target.parent.mkdir(parents=True)
    if path.endswith("attrs.html"):
        target.write_text(
            "{% for name, value in widget.attrs.items %} {{ name }}=[{{ value }}]{% endfor %}"
        )
    else:
        target.write_text('<input data-overridden name="{{ widget.name }}">')
    with _templates_setting(tmp_path):
        out = assert_falls_back(lambda: forms.CheckboxInput({"a": 1}).render("c", True))
    assert "overridden" in out[1] or "[1]" in out[1]


def test_identical_copy_of_bundled_template_is_still_fast(tmp_path):
    # Verification is by source, not by path: a byte-identical override renders identically.
    target = tmp_path / "django/forms/widgets/input.html"
    target.parent.mkdir(parents=True)
    target.write_text(fast_widgets.INPUT_SOURCE)
    with _templates_setting(tmp_path):
        render_both(forms.TextInput, "t", "v")
        with count_template_renders() as calls:
            forms.TextInput().render("t", "v")
        assert calls == []


_FS_AND_APP_DIRS = [
    "django.template.loaders.filesystem.Loader",
    "django.template.loaders.app_directories.Loader",
]
_LOCMEM_BUNDLED = (
    "django.template.loaders.locmem.Loader",
    {
        "django/forms/widgets/text.html": fast_widgets.WRAPPER_SOURCE,
        "django/forms/widgets/input.html": fast_widgets.INPUT_SOURCE,
        "django/forms/widgets/attrs.html": fast_widgets.ATTRS_SOURCE,
    },
)


def _with_loaders(tmp_path, loaders):
    # APP_DIRS can't be combined with an explicit `loaders` option.
    return override_settings(
        FORM_RENDERER="django.forms.renderers.TemplatesSetting",
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "DIRS": [tmp_path],
                "OPTIONS": {"loaders": loaders},
            }
        ],
        INSTALLED_APPS=["django.forms", "dj_fresco", "testapp"],
    )


def test_template_edited_on_disk_without_cached_loader_is_picked_up(tmp_path):
    """Without the cached loader, stock re-reads templates on every render, with
    no signal. The fast path must not keep serving a verification made before
    the file changed.

    The first render is deliberately not compared with stock: stock() reinstalls,
    and install() bumps the generation, which would hide a stale verification."""
    target = tmp_path / "django/forms/widgets/input.html"
    target.parent.mkdir(parents=True)
    target.write_text(fast_widgets.INPUT_SOURCE)
    with _with_loaders(tmp_path, _FS_AND_APP_DIRS):
        forms.TextInput().render("t", "v")  # caches a verification under the old file
        target.write_text('<input data-edited name="{{ widget.name }}">')
        out = assert_same_as_stock(lambda: forms.TextInput().render("t", "v"))
    assert "data-edited" in out[1]


@pytest.mark.parametrize(
    "loaders",
    [
        _FS_AND_APP_DIRS,
        ["django.template.loaders.app_directories.Loader"],
        [_LOCMEM_BUNDLED, *_FS_AND_APP_DIRS],
        [("django.template.loaders.cached.Loader", _FS_AND_APP_DIRS), *_FS_AND_APP_DIRS],
    ],
    ids=["uncached", "app-dirs-only", "locmem-then-uncached", "cached-then-uncached"],
)
def test_uncached_loaders_fall_back(tmp_path, loaders):
    with _with_loaders(tmp_path, loaders):
        assert_falls_back(lambda: forms.TextInput().render("t", "v"))


@pytest.mark.parametrize(
    "loaders",
    [
        [("django.template.loaders.cached.Loader", _FS_AND_APP_DIRS)],
        [_LOCMEM_BUNDLED],
        [_LOCMEM_BUNDLED, ("django.template.loaders.cached.Loader", _FS_AND_APP_DIRS)],
    ],
    ids=["cached", "locmem", "locmem-then-cached"],
)
def test_cached_or_locmem_loaders_are_fast(tmp_path, loaders):
    with _with_loaders(tmp_path, loaders):
        render_both(forms.TextInput, "t", "v")
        with count_template_renders() as calls:
            forms.TextInput().render("t", "v")
        assert calls == []


def test_engine_without_autoescape_falls_back(tmp_path):
    with _templates_setting(tmp_path, autoescape=False):
        out = assert_falls_back(lambda: forms.TextInput({"x": "<"}).render("n", "<v>"))
    assert "<v>" in out[1]


def test_engine_with_string_if_invalid_falls_back(tmp_path):
    with _templates_setting(tmp_path, string_if_invalid="INVALID"):
        assert_falls_back(lambda: forms.TextInput().render("n", "v"))


def test_builtin_overriding_stringformat_falls_back(tmp_path):
    with _templates_setting(tmp_path, builtins=["testapp.templatetags.shout"]):
        out = assert_falls_back(lambda: forms.TextInput({"x": "a"}).render("n", "v"))
    assert 'x="A!"' in out[1]


def test_settings_change_reverifies(tmp_path):
    # Fast with the default renderer; then an override appears via settings: must notice.
    render_both(forms.TextInput, "t", "v")
    target = tmp_path / "django/forms/widgets/text.html"
    target.parent.mkdir(parents=True)
    target.write_text("OVERRIDDEN")
    with _templates_setting(tmp_path):
        out = assert_falls_back(lambda: forms.TextInput().render("t", "v"))
        assert out[1] == "OVERRIDDEN"


def test_same_renderer_reverified_when_templates_change(tmp_path):
    """A renderer instance outlives a TEMPLATES change: its cached verification
    must not (conf.generation() moves on setting_changed)."""
    renderer = renderers.TemplatesSetting()
    with _templates_setting(tmp_path):
        render_both(forms.TextInput, "t", "v", renderer=renderer)
    other = tmp_path / "other"
    target = other / "django/forms/widgets/text.html"
    target.parent.mkdir(parents=True)
    target.write_text("OVERRIDDEN")
    with _templates_setting(other):
        assert forms.TextInput().render("t", "v", renderer=renderer) == "OVERRIDDEN"


def test_test_instrumentation_falls_back():
    """The test runner wraps Template._render to send template_rendered
    (assertTemplateUsed). Under it, widget templates must really render."""
    from django.test.signals import template_rendered
    from django.test.utils import instrumented_test_render

    seen = []

    def rec(sender, template, **kw):
        seen.append(template.name)

    template_rendered.connect(rec)
    real = template_base.Template._render
    template_base.Template._render = instrumented_test_render
    try:
        forms.CheckboxInput().render("c", True)  # fast side only
        assert "django/forms/widgets/checkbox.html" in seen
        out = assert_same_as_stock(lambda: forms.CheckboxInput().render("c", True))
    finally:
        template_base.Template._render = real
        template_rendered.disconnect(rec)
    assert out[0] is SafeString


def test_exceptions_identical():
    class Boom(forms.TextInput):
        def get_context(self, name, value, attrs):
            raise ValueError("boom")

    assert assert_same_as_stock(lambda: Boom().render("n", "v"))[0] == "raise"

    class BadCheck(forms.CheckboxInput):
        pass

    w = lambda: BadCheck(check_test=lambda v: 1 / 0)  # noqa: E731
    assert assert_same_as_stock(lambda: w().render("c", "x"))[0] == "raise"


def test_bad_form_renderer_setting_raises_identically():
    widgets_mod.get_default_renderer.cache_clear()
    try:
        with override_settings(FORM_RENDERER="nope.Renderer"):
            widgets_mod.get_default_renderer.cache_clear()
            assert assert_same_as_stock(lambda: forms.TextInput().render("n", "v"))[0] == "raise"
    finally:
        widgets_mod.get_default_renderer.cache_clear()


def test_uninstalled_is_stock():
    with stock():
        assert widgets_mod.Widget.render is fast_widgets._STOCK_WIDGET_RENDER
        with count_template_renders() as calls:
            forms.TextInput().render("n", "v")
        assert calls


def test_ignore_test_instrumentation_option():
    from django.test.utils import instrumented_test_render

    import dj_fresco

    real = template_base.Template._render
    template_base.Template._render = instrumented_test_render
    try:
        dj_fresco.uninstall()
        dj_fresco.install(ignore_test_instrumentation=True)
        with count_template_renders() as calls:
            fast = forms.CheckboxInput({"a": "<"}).render("c", True)
        assert calls == []
        with stock():
            slow = forms.CheckboxInput({"a": "<"}).render("c", True)
        assert (type(fast), fast) == (type(slow), slow)
    finally:
        template_base.Template._render = real
        dj_fresco.uninstall()
        dj_fresco.install()


def test_lazy_safestring_attr_is_not_escaped():
    """Found by the differential tests: "%s" % lazy(f, SafeString)() is a
    SafeString (CPython hands back __str__()'s result when it is the whole
    output), so stock leaves it unescaped even though the proxy is not SafeData."""
    safe = lazy(lambda: mark_safe("<b>&</b>"), SafeString)()
    plain = lazy(lambda: "<b>&</b>", str)()
    out = assert_same_as_stock(lambda: forms.TextInput({"s": safe, "p": plain}).render("n", safe))
    assert 's="<b>&</b>"' in out[1] and 'p="&lt;b&gt;&amp;&lt;/b&gt;"' in out[1]
    with count_template_renders() as calls:
        forms.TextInput({"s": safe, "p": plain}).render("n", safe)
    assert calls == []
