"""Render Django's form templates without the template engine.

Stock `Widget.render()` is `get_context()` + `renderer.render(template_name)`.
For every <input> widget that template is a three-level include chain:
`checkbox.html` -> `input.html` -> `attrs.html`. A <select> includes
`select_option.html` once per option. In the admin changelist that is three
`Template.render` calls per row for the action checkbox alone.

Covered templates (each is a Python function producing the template's raw
output, newlines included; the renderer's `.strip()` is applied last):

* the <input> family, `select.html` (+ `select_option.html`), `textarea.html`;
* the admin's `date.html`/`time.html` wrappers and `split_datetime.html`;
* the form layouts `div.html` (`{{ form }}`), `p.html`, `table.html`, `ul.html`
  and `field.html`;
* `django/forms/label.html` (`BoundField.label_tag`) and the error-list
  templates for an *empty* `ErrorList` (both via `RenderableMixin.render`).

The fast path keeps `get_context()` (so `format_value`, `build_attrs`,
`optgroups`, `create_option` and any subclass override still run, exactly as
stock) and only replaces the template rendering, and only when all of these
hold:

* the renderer is a stock `DjangoTemplates` or `TemplatesSetting` instance
  whose `render`/`get_template` are Django's own;
* resolving the template name through that renderer (and its includes through
  the resolved template's engine) yields templates whose *source* is exactly
  Django's bundled source, on an engine with autoescape on, no
  `string_if_invalid`, only the cached or locmem loader, and Django's own
  `include`/`for`/`if`/`with`/`stringformat` (verified once per renderer, per
  template name, per `conf.generation()`);
* `Template._render` is Django's own (the test runner instruments it to send
  `template_rendered`; `assertTemplateUsed` must keep working);
* the context has exactly the keys stock builds for that template, and every
  value the templates print or test is of a type whose rendering is known
  exactly (see `_attr_value`, `_label`).

Anything else returns None and the caller continues with stock rendering.
"""

import html
from decimal import Decimal
from pathlib import Path

import django
import django.forms
from django.forms import boundfield as boundfield_mod
from django.forms import renderers as renderers_mod
from django.forms import utils as forms_utils
from django.forms import widgets as widgets_mod
from django.forms.models import ModelChoiceIteratorValue
from django.template import base as template_base
from django.template import defaultfilters, defaulttags, loader_tags
from django.template.backends import django as backend_django
from django.template.loaders import cached as cached_loader
from django.template.loaders import locmem as locmem_loader
from django.utils.functional import Promise
from django.utils.safestring import SafeString

from . import conf

INPUT = "django/forms/widgets/input.html"
ATTRS = "django/forms/widgets/attrs.html"
SELECT = "django/forms/widgets/select.html"
SELECT_OPTION = "django/forms/widgets/select_option.html"
TEXTAREA = "django/forms/widgets/textarea.html"
DATE = "django/forms/widgets/date.html"
TIME = "django/forms/widgets/time.html"
ADMIN_DATE = "admin/widgets/date.html"
ADMIN_TIME = "admin/widgets/time.html"
ADMIN_SPLIT = "admin/widgets/split_datetime.html"
RADIO = "django/forms/widgets/radio.html"
CHECKBOX_SELECT = "django/forms/widgets/checkbox_select.html"
ADMIN_RADIO = "admin/widgets/radio.html"
MULTIPLE_INPUT = "django/forms/widgets/multiple_input.html"
RADIO_OPTION = "django/forms/widgets/radio_option.html"
CHECKBOX_OPTION = "django/forms/widgets/checkbox_option.html"
INPUT_OPTION = "django/forms/widgets/input_option.html"
FORM_DIV = "django/forms/div.html"
FORM_P = "django/forms/p.html"
FORM_TABLE = "django/forms/table.html"
FORM_UL = "django/forms/ul.html"
FIELD = "django/forms/field.html"
LABEL = "django/forms/label.html"
FORM_ATTRS = "django/forms/attrs.html"
ERRORS = "django/forms/errors/list/default.html"
ERRORS_UL = "django/forms/errors/list/ul.html"

# Exactly what Django 5.2-6.1 ship. install() re-reads the bundled files and
# disables the fast path for any name whose include chain has a file that differs.
INPUT_SOURCE = (
    '<input type="{{ widget.type }}" name="{{ widget.name }}"'
    "{% if widget.value != None %} value=\"{{ widget.value|stringformat:'s' }}\"{% endif %}"
    '{% include "django/forms/widgets/attrs.html" %}>\n'
)
ATTRS_SOURCE = (
    "{% for name, value in widget.attrs.items %}{% if value is not False %} {{ name }}"
    "{% if value is not True %}=\"{{ value|stringformat:'s' }}\"{% endif %}{% endif %}"
    "{% endfor %}"
)
WRAPPER_SOURCE = '{% include "django/forms/widgets/input.html" %}\n'
WRAPPERS = (
    "checkbox",
    "color",
    "date",
    "datetime",
    "email",
    "hidden",
    "number",
    "password",
    "search",
    "tel",
    "text",
    "time",
    "url",
)
SELECT_SOURCE = (
    '<select name="{{ widget.name }}"{% include "django/forms/widgets/attrs.html" %}>'
    "{% for group_name, group_choices, group_index in widget.optgroups %}"
    '{% if group_name %}\n  <optgroup label="{{ group_name }}">{% endif %}'
    "{% for option in group_choices %}\n  {% include option.template_name with widget=option %}"
    "{% endfor %}{% if group_name %}\n  </optgroup>{% endif %}{% endfor %}\n</select>\n"
)
SELECT_OPTION_SOURCE = (
    "<option value=\"{{ widget.value|stringformat:'s' }}\""
    '{% include "django/forms/widgets/attrs.html" %}>{{ widget.label }}</option>\n'
)
TEXTAREA_SOURCE = (
    '<textarea name="{{ widget.name }}"{% include "django/forms/widgets/attrs.html" %}>\n'
    "{% if widget.value %}{{ widget.value }}{% endif %}</textarea>\n"
)
ADMIN_DATE_SOURCE = '<p class="date">\n  {% include "django/forms/widgets/date.html" %}\n</p>\n'
ADMIN_TIME_SOURCE = '<p class="time">\n  {% include "django/forms/widgets/time.html" %}\n</p>\n'
ADMIN_SPLIT_SOURCE = (
    '<p class="datetime">\n'
    '  <label {% if widget.attrs.id %}for="{{ widget.subwidgets.0.attrs.id }}"{% endif %}>'
    "{{ date_label }}</label> "
    "{% with widget=widget.subwidgets.0 %}{% include widget.template_name %}{% endwith %}<br>\n"
    '  <label {% if widget.attrs.id %}for="{{ widget.subwidgets.1.attrs.id }}"{% endif %}>'
    "{{ time_label }}</label> "
    "{% with widget=widget.subwidgets.1 %}{% include widget.template_name %}{% endwith %}\n"
    "</p>\n"
)
# Django 5.2: no <label>s.
ADMIN_SPLIT_SOURCE_52 = (
    '<p class="datetime">\n'
    "  {{ date_label }} "
    "{% with widget=widget.subwidgets.0 %}{% include widget.template_name %}{% endwith %}<br>\n"
    "  {{ time_label }} "
    "{% with widget=widget.subwidgets.1 %}{% include widget.template_name %}{% endwith %}\n"
    "</p>\n"
)
LABEL_SOURCE = (
    "{% if use_tag %}<{{ tag }}{% include 'django/forms/attrs.html' %}>{{ label }}</{{ tag }}>"
    "{% else %}{{ label }}{% endif %}\n"
)
FORM_ATTRS_SOURCE = ATTRS_SOURCE.replace("widget.attrs.items", "attrs.items")
MULTIPLE_INPUT_WRAPPER_SOURCE = '{% include "django/forms/widgets/multiple_input.html" %}\n'
MULTIPLE_INPUT_SOURCE = (
    '{% with id=widget.attrs.id %}<div{% if id %} id="{{ id }}"{% endif %}'
    '{% if widget.attrs.class %} class="{{ widget.attrs.class }}"{% endif %}>'
    "{% for group, options, index in widget.optgroups %}{% if group %}\n"
    "  <div><label>{{ group }}</label>{% endif %}{% for option in options %}<div>\n"
    "    {% include option.template_name with widget=option %}</div>{% endfor %}"
    "{% if group %}\n  </div>{% endif %}{% endfor %}\n</div>{% endwith %}\n"
)
OPTION_WRAPPER_SOURCE = '{% include "django/forms/widgets/input_option.html" %}\n'
INPUT_OPTION_SOURCE = (
    "{% if widget.wrap_label %}<label{% if widget.attrs.id %} "
    'for="{{ widget.attrs.id }}"{% endif %}>{% endif %}'
    '{% include "django/forms/widgets/input.html" %}'
    "{% if widget.wrap_label %} {{ widget.label }}</label>{% endif %}\n"
)
FORM_P_SOURCE = (
    "{{ errors }}\n"
    "{% if errors and not fields %}\n"
    "  <p>{% for field in hidden_fields %}{{ field }}{% endfor %}</p>\n"
    "{% endif %}\n"
    "{% for field, errors in fields %}\n"
    "  {{ errors }}\n"
    '  <p{% with classes=field.css_classes %}{% if classes %} class="{{ classes }}"{% endif %}{% endwith %}>\n'
    "    {% if field.label %}{{ field.label_tag }}{% endif %}\n"
    "    {{ field }}\n"
    "    {% if field.help_text %}\n"
    '      <span class="helptext"{% if field.auto_id %} id="{{ field.auto_id }}_helptext"{% endif %}>{{ field.help_text|safe }}</span>\n'
    "    {% endif %}\n"
    "    {% if forloop.last %}\n"
    "      {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "    {% endif %}\n"
    "  </p>\n"
    "{% endfor %}\n"
    "{% if not fields and not errors %}\n"
    "  {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "{% endif %}\n"
)
FORM_TABLE_SOURCE = (
    "{% if errors %}\n"
    "  <tr>\n"
    '    <td colspan="2">\n'
    "      {{ errors }}\n"
    "      {% if not fields %}\n"
    "        {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "      {% endif %}\n"
    "    </td>\n"
    "  </tr>\n"
    "{% endif %}\n"
    "{% for field, errors in fields %}\n"
    '  <tr{% with classes=field.css_classes %}{% if classes %} class="{{ classes }}"{% endif %}{% endwith %}>\n'
    "    <th>{% if field.label %}{{ field.label_tag }}{% endif %}</th>\n"
    "    <td>\n"
    "      {{ errors }}\n"
    "      {{ field }}\n"
    "      {% if field.help_text %}\n"
    "        <br>\n"
    '        <span class="helptext"{% if field.auto_id %} id="{{ field.auto_id }}_helptext"{% endif %}>{{ field.help_text|safe }}</span>\n'
    "      {% endif %}\n"
    "      {% if forloop.last %}\n"
    "        {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "      {% endif %}\n"
    "    </td>\n"
    "  </tr>\n"
    "{% endfor %}\n"
    "{% if not fields and not errors %}\n"
    "  {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "{% endif %}\n"
)
FORM_UL_SOURCE = (
    "{% if errors %}\n"
    "  <li>\n"
    "    {{ errors }}\n"
    "  {% if not fields %}\n"
    "    {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "  {% endif %}\n"
    "  </li>\n"
    "{% endif %}\n"
    "{% for field, errors in fields %}\n"
    '  <li{% with classes=field.css_classes %}{% if classes %} class="{{ classes }}"{% endif %}{% endwith %}>\n'
    "    {{ errors }}\n"
    "    {% if field.label %}{{ field.label_tag }}{% endif %}\n"
    "    {{ field }}\n"
    "    {% if field.help_text %}\n"
    '      <span class="helptext"{% if field.auto_id %} id="{{ field.auto_id }}_helptext"{% endif %}>{{ field.help_text|safe }}</span>\n'
    "    {% endif %}\n"
    "    {% if forloop.last %}\n"
    "      {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "    {% endif %}\n"
    "  </li>\n"
    "{% endfor %}\n"
    "{% if not fields and not errors %}\n"
    "  {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "{% endif %}\n"
)
FORM_DIV_SOURCE = (
    "{{ errors }}\n"
    "{% if errors and not fields %}\n"
    "  <div>{% for field in hidden_fields %}{{ field }}{% endfor %}</div>\n"
    "{% endif %}\n"
    "{% for field, errors in fields %}\n"
    "  <div{% with classes=field.css_classes %}{% if classes %} "
    'class="{{ classes }}"{% endif %}{% endwith %}>\n'
    "    {{ field.as_field_group }}\n"
    "    {% if forloop.last %}\n"
    "      {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "    {% endif %}\n"
    "</div>\n"
    "{% endfor %}\n"
    "{% if not fields and not errors %}\n"
    "  {% for field in hidden_fields %}{{ field }}{% endfor %}\n"
    "{% endif %}\n"
)
FIELD_SOURCE = (
    "{% if field.use_fieldset %}\n"
    "  <fieldset{% if field.aria_describedby %} "
    'aria-describedby="{{ field.aria_describedby }}"{% endif %}>\n'
    "  {% if field.label %}{{ field.legend_tag }}{% endif %}\n"
    "{% else %}\n"
    "  {% if field.label %}{{ field.label_tag }}{% endif %}\n"
    "{% endif %}\n"
    '{% if field.help_text %}<div class="helptext"{% if field.auto_id %} '
    'id="{{ field.auto_id }}_helptext"{% endif %}>{{ field.help_text|safe }}</div>{% endif %}\n'
    "{{ field.errors }}\n"
    "{{ field }}{% if field.use_fieldset %}</fieldset>{% endif %}\n"
)
ERRORS_SOURCE = '{% include "django/forms/errors/list/ul.html" %}'
ERRORS_UL_SOURCE = (
    '{% if errors %}<ul class="{{ error_class }}"{% if errors.field_id %} '
    'id="{{ errors.field_id }}_error"{% endif %}>'
    "{% for error in errors %}<li>{{ error }}</li>{% endfor %}</ul>{% endif %}"
)

_FORMS_TEMPLATES = Path(django.forms.__file__).parent / "templates"
_ADMIN_TEMPLATES = Path(django.__file__).parent / "contrib" / "admin" / "templates"


def _bundled(name):
    return (_ADMIN_TEMPLATES if name.startswith("admin/") else _FORMS_TEMPLATES) / name


# Populated by enable(): template name -> expected source, and the include
# chain each name renders.
_EXPECTED = {}
_CHAINS = {}
TEMPLATES = frozenset()

_ON: bool = False
disabled_reason: str | None = None

# Stock callables, captured at import (before anything here is installed).
_STOCK_WIDGET_RENDER = widgets_mod.Widget.render
_STOCK_WIDGET__RENDER = widgets_mod.Widget._render
_STOCK_BASE_RENDER = renderers_mod.BaseRenderer.render
_STOCK_GET_TEMPLATE = {
    renderers_mod.DjangoTemplates: renderers_mod.EngineMixin.get_template,
    renderers_mod.TemplatesSetting: renderers_mod.TemplatesSetting.get_template,
}
_STOCK_BACKEND_TEMPLATE_RENDER = backend_django.Template.render
_STOCK_FILTERS = {"stringformat": defaultfilters.stringformat, "safe": defaultfilters.safe}
_STABLE_LOADERS = (cached_loader.Loader, locmem_loader.Loader)
_STOCK_TAGS = {
    "include": loader_tags.do_include,
    "for": defaulttags.do_for,
    "if": defaulttags.do_if,
    "with": defaulttags.do_with,
}
_STOCK_RENDERABLE_RENDER = forms_utils.RenderableMixin.render
_MCIV = ModelChoiceIteratorValue
_ERROR_LIST = forms_utils.ErrorList
_BOUND_FIELD = boundfield_mod.BoundField


def _stock_template_render():
    """Django's own `Template._render`, or None if it is already wrapped."""
    fn = template_base.Template.__dict__.get("_render")
    if getattr(fn, "__module__", None) == "django.template.base":
        return fn
    return None


_STOCK_TEMPLATE__RENDER = _stock_template_render()
IGNORE_TEST_INSTRUMENTATION: bool = False  # set by install()


def _instrumented_render():
    from django.test.utils import instrumented_test_render

    return instrumented_test_render


_html_escape = html.escape  # django.utils.html.escape is SafeString(html.escape(str(text)))


def _escape(s):
    # html.escape() is five str.replace() calls; most attribute text needs none.
    if "&" in s or "<" in s or ">" in s or '"' in s or "'" in s:
        return _html_escape(s)
    return s


_VERIFIED_KEY = "_dj_fresco_verified"


_SOURCES = {
    INPUT: INPUT_SOURCE,
    ATTRS: ATTRS_SOURCE,
    **{f"django/forms/widgets/{w}.html": WRAPPER_SOURCE for w in WRAPPERS},
    SELECT: SELECT_SOURCE,
    SELECT_OPTION: SELECT_OPTION_SOURCE,
    TEXTAREA: TEXTAREA_SOURCE,
    ADMIN_DATE: ADMIN_DATE_SOURCE,
    ADMIN_TIME: ADMIN_TIME_SOURCE,
    ADMIN_SPLIT: (ADMIN_SPLIT_SOURCE, ADMIN_SPLIT_SOURCE_52),
    RADIO: MULTIPLE_INPUT_WRAPPER_SOURCE,
    CHECKBOX_SELECT: MULTIPLE_INPUT_WRAPPER_SOURCE,
    ADMIN_RADIO: MULTIPLE_INPUT_WRAPPER_SOURCE,
    MULTIPLE_INPUT: MULTIPLE_INPUT_SOURCE,
    RADIO_OPTION: OPTION_WRAPPER_SOURCE,
    CHECKBOX_OPTION: OPTION_WRAPPER_SOURCE,
    INPUT_OPTION: INPUT_OPTION_SOURCE,
    FORM_DIV: FORM_DIV_SOURCE,
    FORM_P: FORM_P_SOURCE,
    FORM_TABLE: FORM_TABLE_SOURCE,
    FORM_UL: FORM_UL_SOURCE,
    FIELD: FIELD_SOURCE,
    LABEL: LABEL_SOURCE,
    FORM_ATTRS: FORM_ATTRS_SOURCE,
    ERRORS: ERRORS_SOURCE,
    ERRORS_UL: ERRORS_UL_SOURCE,
}

# Template name -> every template its rendering can include (verified through
# the top template's engine, as IncludeNode resolves them).
_ALL_CHAINS = {
    INPUT: (INPUT, ATTRS),
    **{
        f"django/forms/widgets/{w}.html": (f"django/forms/widgets/{w}.html", INPUT, ATTRS)
        for w in WRAPPERS
    },
    SELECT: (SELECT, ATTRS, SELECT_OPTION),
    TEXTAREA: (TEXTAREA, ATTRS),
    ADMIN_DATE: (ADMIN_DATE, DATE, INPUT, ATTRS),
    ADMIN_TIME: (ADMIN_TIME, TIME, INPUT, ATTRS),
    ADMIN_SPLIT: (ADMIN_SPLIT, DATE, TIME, INPUT, ATTRS),
    **{
        name: (name, MULTIPLE_INPUT, RADIO_OPTION, CHECKBOX_OPTION, INPUT_OPTION, INPUT, ATTRS)
        for name in (RADIO, CHECKBOX_SELECT, ADMIN_RADIO)
    },
    FORM_DIV: (FORM_DIV,),  # field.html is rendered by as_field_group(), not included
    FORM_P: (FORM_P,),
    FORM_TABLE: (FORM_TABLE,),
    FORM_UL: (FORM_UL,),
    FIELD: (FIELD,),
    LABEL: (LABEL, FORM_ATTRS),
    ERRORS: (ERRORS, ERRORS_UL),
    ERRORS_UL: (ERRORS_UL,),
}


def enable():
    """Check the bundled templates are the ones this module was written against."""
    global _ON, TEMPLATES, disabled_reason
    ok = {}
    expected = {}
    for name, sources in _SOURCES.items():
        # A tuple lists every bundled variant (per Django version) there is code for.
        accepted = sources if type(sources) is tuple else (sources,)
        try:
            on_disk = _bundled(name).read_text(encoding="utf-8")
        except OSError:
            on_disk = None
        ok[name] = on_disk in accepted
        if ok[name]:
            expected[name] = on_disk
    if not (ok[INPUT] and ok[ATTRS]) or _STOCK_TEMPLATE__RENDER is None:
        _ON = False
        TEMPLATES = frozenset()
        disabled_reason = "Django's bundled input.html/attrs.html differ from the known source"
        if _STOCK_TEMPLATE__RENDER is None:
            disabled_reason = "Template._render was already wrapped when dj_fresco was imported"
        return False
    _EXPECTED.clear()
    _EXPECTED.update(expected)
    _RAW[ADMIN_SPLIT] = _SPLIT_VARIANTS.get(expected.get(ADMIN_SPLIT), _admin_split)
    _CHAINS.clear()
    _CHAINS.update(
        {name: chain for name, chain in _ALL_CHAINS.items() if all(ok[n] for n in chain)}
    )
    TEMPLATES = frozenset(_CHAINS)
    disabled_reason = None
    _ON = True
    return True


def disable():
    global _ON
    _ON = False


# --- the patched Widget.render and RenderableMixin.render ----------------------


def render(self, name, value, attrs=None, renderer=None):
    """Widget.render: stock semantics, template engine skipped when provably identical."""
    template_name = self.template_name
    if (
        not _ON
        or type(template_name) is not str
        or template_name not in TEMPLATES
        or type(self)._render is not _STOCK_WIDGET__RENDER
        or "_render" in self.__dict__
    ):
        return _STOCK_WIDGET_RENDER(self, name, value, attrs, renderer)
    # Stock order: get_context() first, then self.template_name, then the renderer.
    context = self.get_context(name, value, attrs)
    template_name = self.template_name
    if renderer is None:
        renderer = widgets_mod.get_default_renderer()
    out = render_template(template_name, context, renderer)
    if out is None:
        return _STOCK_WIDGET__RENDER(self, template_name, context, renderer)
    return SafeString(out)


def renderable_render(self, template_name=None, context=None, renderer=None):
    """RenderableMixin.render (also __str__/__html__): forms, error lists, labels."""
    renderer = renderer or self.renderer
    template = template_name or self.template_name
    context = context or self.get_context()
    if _ON and type(template) is str and template in TEMPLATES:
        out = render_template(template, context, renderer)
        if out is not None:
            return forms_utils.mark_safe(out)
    return forms_utils.mark_safe(renderer.render(template, context))


def render_template(template_name, context, renderer):
    """What renderer.render(template_name, context) would return (a str), or None."""
    if type(context) is not dict:
        return None
    keys = _CONTEXT_KEYS.get(template_name)
    if keys is None or context.keys() != keys:
        return None
    if not _renderer_ok(renderer) or not _verified(renderer, template_name):
        return None
    raw = _RAW[template_name](context)
    if raw is None:
        return None
    return raw.strip()  # BaseRenderer.render


def _renderer_ok(renderer):
    rcls = type(renderer)
    stock_get_template = _STOCK_GET_TEMPLATE.get(rcls)
    if (
        stock_get_template is None
        or rcls.render is not _STOCK_BASE_RENDER
        or rcls.get_template is not stock_get_template
    ):
        return False
    rdict = renderer.__dict__
    if "render" in rdict or "get_template" in rdict:
        return False
    tr = template_base.Template._render
    if tr is not _STOCK_TEMPLATE__RENDER and not (  # noqa: SIM103 - M7 targets this
        IGNORE_TEST_INSTRUMENTATION and tr is _instrumented_render()
    ):
        # The test runner's instrumented_test_render sends template_rendered
        # (assertTemplateUsed); anything else wrapping _render may change output.
        return False
    return True


# --- the templates, as Python -------------------------------------------------
# Each function returns the template's raw output (before the renderer's
# .strip()) for the given context, or None if any value is outside what it
# can prove identical. `w` is the dict bound to `widget` in the template.


def _attrs(attrs):
    """attrs.html (widgets/ and forms/): the attribute list for `attrs`."""
    if type(attrs) is not dict or "items" in attrs:
        # `widget.attrs.items` resolves attrs["items"] before the method.
        return None
    parts = []
    for raw_key, raw_v in attrs.items():
        if raw_v is False:
            continue
        key = _text(raw_key)
        if key is None:
            return None
        if raw_v is True:
            parts += (" ", key)
        else:
            v = _attr_value(raw_v)
            if v is None:
                return None
            parts += (" ", key, '="', v, '"')
    return "".join(parts)


def _input(w):
    """input.html"""
    if type(w) is not dict:
        return None
    try:
        itype = w["type"]
        wname = w["name"]
        wvalue = w["value"]
        attrs = w["attrs"]
    except KeyError:
        return None
    itype = _text(itype)
    wname = _text(wname)
    if itype is None or wname is None:
        return None
    a = _attrs(attrs)
    if a is None:
        return None
    if wvalue is None or (type(wvalue) is _MCIV and not _ne_none(wvalue)):
        return f'<input type="{itype}" name="{wname}"{a}>\n'
    v = _attr_value(wvalue)
    if v is None:
        return None
    return f'<input type="{itype}" name="{wname}" value="{v}"{a}>\n'


def _ne_none(v):
    """`{% if widget.value != None %}` for a ModelChoiceIteratorValue (its
    __eq__ compares .value, so one over None is "equal" to None). The smartif
    operator turns an exception into False."""
    try:
        return bool(v != None)  # noqa: E711 - the template's comparison
    except Exception:  # noqa: BLE001
        return False


def _wrapper(w):
    """checkbox.html, text.html, ...: `{% include "…/input.html" %}\n`"""
    r = _input(w)
    return None if r is None else r + "\n"


def _select(w):
    """select.html"""
    if type(w) is not dict:
        return None
    try:
        wname = w["name"]
        attrs = w["attrs"]
        optgroups = w["optgroups"]
    except KeyError:
        return None
    wname = _text(wname)
    a = _attrs(attrs)
    if wname is None or a is None or type(optgroups) is not list:
        return None
    parts = ['<select name="', wname, '"', a, ">"]
    for group in optgroups:
        if type(group) is not tuple or len(group) != 3:
            return None
        group_name, group_choices, _ = group
        if type(group_choices) is not list:
            return None
        label = _group_label(group_name)
        if label is _FAIL:
            return None
        if label is not None:
            parts += ('\n  <optgroup label="', label, '">')
        for option in group_choices:
            r = _option(option)
            if r is None:
                return None
            parts += ("\n  ", r)
        if label is not None:
            parts.append("\n  </optgroup>")
    parts.append("\n</select>\n")
    return "".join(parts)


_FAIL = object()


def _group_label(group_name):
    """`{% if group %}...{{ group }}`: the printed name, None if falsy, or _FAIL."""
    if group_name is None:
        return None
    t = type(group_name)
    if t is not str and t is not SafeString and not _is_lazy(group_name):
        return _FAIL
    if not group_name:
        return None
    label = _label(group_name)
    return _FAIL if label is None else label


def _option(o):
    """`{% include option.template_name with widget=option %}`: select_option.html"""
    if type(o) is not dict:
        return None
    try:
        template_name = o["template_name"]
        value = o["value"]
        label = o["label"]
        attrs = o["attrs"]
    except KeyError:
        return None
    if type(template_name) is not str or template_name != SELECT_OPTION:
        return None
    value = _attr_value(value)
    a = _attrs(attrs)
    label = _label(label)
    if value is None or a is None or label is None:
        return None
    return f'<option value="{value}"{a}>{label}</option>\n'


def _textarea(w):
    """textarea.html"""
    if type(w) is not dict:
        return None
    try:
        wname = w["name"]
        wvalue = w["value"]
        attrs = w["attrs"]
    except KeyError:
        return None
    wname = _text(wname)
    a = _attrs(attrs)
    if wname is None or a is None:
        return None
    if wvalue is None:
        body = ""
    else:
        t = type(wvalue)
        if t is not str and t is not SafeString:
            return None
        body = _text(wvalue) if wvalue else ""  # {% if widget.value %}
    return f'<textarea name="{wname}"{a}>\n{body}</textarea>\n'


def _multiple_input(w):
    """radio.html / checkbox_select.html -> multiple_input.html"""
    if type(w) is not dict:
        return None
    try:
        attrs = w["attrs"]
        optgroups = w["optgroups"]
    except KeyError:
        return None
    if type(attrs) is not dict or type(optgroups) is not list:
        return None
    # {% with id=widget.attrs.id %}: a missing key is string_if_invalid ("");
    # {% if widget.attrs.class %}: a missing key is false.
    wid = _optional_text(attrs.get("id"))
    cls = _optional_text(attrs.get("class"))
    if wid is _FAIL or cls is _FAIL:
        return None
    parts = ["<div"]
    if wid:
        parts += (' id="', wid, '"')
    if cls:
        parts += (' class="', cls, '"')
    parts.append(">")
    for group in optgroups:
        if type(group) is not tuple or len(group) != 3:
            return None
        group_name, options, _ = group
        if type(options) is not list:
            return None
        label = _group_label(group_name)
        if label is _FAIL:
            return None
        if label is not None:
            parts += ("\n  <div><label>", label, "</label>")
        for option in options:
            r = _input_option(option)
            if r is None:
                return None
            parts += ("<div>\n    ", r, "</div>")
        if label is not None:
            parts.append("\n  </div>")
    parts.append("\n</div>\n")
    return "".join(parts)


_CHOICE_OPTIONS = (RADIO_OPTION, CHECKBOX_OPTION)


def _input_option(o):
    """`{% include option.template_name with widget=option %}`:
    radio_option.html / checkbox_option.html -> input_option.html -> input.html"""
    if type(o) is not dict:
        return None
    try:
        template_name = o["template_name"]
        wrap_label = o["wrap_label"]
        label = o["label"]
        attrs = o["attrs"]
    except KeyError:
        return None
    if type(template_name) is not str or template_name not in _CHOICE_OPTIONS:
        return None
    if type(wrap_label) is not bool or type(attrs) is not dict:
        return None
    r = _input(o)
    if r is None:
        return None
    if not wrap_label:
        return r + "\n\n"
    oid = _optional_text(attrs.get("id"))
    label = _label(label)
    if oid is _FAIL or label is None:
        return None
    if oid:
        return f'<label for="{oid}">{r} {label}</label>\n\n'
    return f"<label>{r} {label}</label>\n\n"


def _optional_text(v):
    """`{% if v %}...{{ v }}` for an optional str: the text, "" if falsy, or _FAIL."""
    if v is None:
        return ""
    t = type(v)
    if t is not str and t is not SafeString:
        return _FAIL
    return _text(v) if v else ""


# --- form layout -----------------------------------------------------------------
# These print objects (BoundFields, error lists, method results), so they go
# through Django's own render_value_in_context(). All structural checks come
# first: once a method with effects (as_field_group(), a widget's queryset)
# has run, the function must not return None and make the caller render again.


class _RenderContext:
    """What render_value_in_context() reads from the Context make_context() builds."""

    use_tz = None
    use_l10n = None
    autoescape = True


_RENDER_CONTEXT = _RenderContext()


def _print(v):
    """`{{ v }}`"""
    return template_base.render_value_in_context(v, _RENDER_CONTEXT)


def _lookup(obj, name):
    """Variable("x.name") resolved against an exact BoundField: its __getitem__
    rejects str keys, so this is getattr(), then a call if callable."""
    try:
        v = getattr(obj, name)
        if callable(v):
            if getattr(v, "do_not_call_in_templates", False):
                pass
            elif getattr(v, "alters_data", False):
                return ""  # string_if_invalid
            else:
                v = v()
    except Exception as e:
        if getattr(e, "silent_variable_failure", False):
            return ""  # string_if_invalid
        raise
    return v


def _form_context_ok(errors, fields, hidden_fields, *, field_errors):
    """The structure the form layout templates iterate, checked before anything
    with side effects runs (so a fallback never repeats one)."""
    if type(fields) is not list or type(hidden_fields) is not list or callable(errors):
        return False
    for item in fields:
        if type(item) is not tuple or len(item) != 2 or type(item[0]) is not _BOUND_FIELD:
            return False
        # `{% for field, errors in fields %}{{ errors }}`: a callable would be called.
        if field_errors and callable(item[1]):
            return False
    return True


def _form_div(context):
    """django/forms/div.html (Form.__str__, as_div())"""
    errors = context["errors"]
    fields = context["fields"]
    hidden_fields = context["hidden_fields"]
    if not _form_context_ok(errors, fields, hidden_fields, field_errors=False):
        return None
    # From here on, always a result.
    parts = [_print(errors), "\n"]
    if errors and not fields:
        parts += ("\n  <div>", *map(_print, hidden_fields), "</div>\n")
    parts.append("\n")
    last = len(fields) - 1
    for i, (bf, _) in enumerate(fields):  # ty: ignore[not-iterable] - 2-tuples, checked above
        parts.append("\n  <div")
        classes = _lookup(bf, "css_classes")
        if classes:
            parts += (' class="', _print(classes), '"')
        parts += (">\n    ", _print(_lookup(bf, "as_field_group")), "\n    ")
        if i == last:
            parts += ("\n      ", *map(_print, hidden_fields), "\n    ")
        parts.append("\n</div>\n")
    parts.append("\n")
    if not fields and not errors:
        parts += ("\n  ", *map(_print, hidden_fields), "\n")
    parts.append("\n")
    return "".join(parts)


class _Layout:
    """The literal text around each piece of p.html, table.html and ul.html.
    `errors_*` wrap the form's own errors (p.html prints them bare instead)."""

    def __init__(self, **parts):
        self.__dict__.update(parts)


_P = _Layout(
    errors_open=None,
    hidden_only=("\n  <p>", "</p>\n"),
    row_open="\n  ",
    row_errors_after="\n  <p",
    row_tag_end=">\n    ",
    label=("", "\n    "),
    field_after="\n    ",
    help=("\n      ", "\n    "),
    after_help="\n    ",
    last=("\n      ", "\n    "),
    row_close="\n  </p>\n",
)
_TABLE = _Layout(
    errors_open=('\n  <tr>\n    <td colspan="2">\n      ', "\n      "),
    errors_hidden=("\n        ", "\n      "),
    errors_close="\n    </td>\n  </tr>\n",
    row_open="\n  <tr",
    row_tag_end=">\n    <th>",
    label=("", "</th>\n    <td>\n      "),
    field_after="\n      ",
    help=("\n        <br>\n        ", "\n      "),
    after_help="\n      ",
    last=("\n        ", "\n      "),
    row_close="\n    </td>\n  </tr>\n",
)
_UL = _Layout(
    errors_open=("\n  <li>\n    ", "\n  "),
    errors_hidden=("\n    ", "\n  "),
    errors_close="\n  </li>\n",
    row_open="\n  <li",
    row_tag_end=">\n    ",
    label=("", "\n    "),
    field_after="\n    ",
    help=("\n      ", "\n    "),
    after_help="\n    ",
    last=("\n      ", "\n    "),
    row_close="\n  </li>\n",
)
_FORM_KEYS = frozenset({"form", "fields", "hidden_fields", "errors"})


def _form_rows(context, layout):
    """django/forms/p.html, table.html, ul.html (as_p(), as_table(), as_ul())"""
    errors = context["errors"]
    fields = context["fields"]
    hidden_fields = context["hidden_fields"]
    if not _form_context_ok(errors, fields, hidden_fields, field_errors=True):
        return None
    # From here on, always a result.
    parts = []
    if layout.errors_open is None:  # p.html
        parts += (_print(errors), "\n")
        if errors and not fields:
            parts += (layout.hidden_only[0], *map(_print, hidden_fields), layout.hidden_only[1])
    elif errors:
        parts += (layout.errors_open[0], _print(errors), layout.errors_open[1])
        if not fields:
            parts += (layout.errors_hidden[0], *map(_print, hidden_fields), layout.errors_hidden[1])
        parts.append(layout.errors_close)
    parts.append("\n")
    last = len(fields) - 1
    for i, (bf, field_errors) in enumerate(fields):
        parts.append(layout.row_open)
        if layout.errors_open is None:  # p.html prints the field's errors before <p>
            parts += (_print(field_errors), layout.row_errors_after)
        classes = _lookup(bf, "css_classes")
        if classes:
            parts += (' class="', _print(classes), '"')
        parts.append(layout.row_tag_end)
        if layout is _UL:
            parts += (_print(field_errors), "\n    ")
        if _lookup(bf, "label"):
            parts.append(_print(_lookup(bf, "label_tag")))
        parts.append(layout.label[1])
        if layout is _TABLE:
            parts += (_print(field_errors), "\n      ")
        parts += (_print(bf), layout.field_after)
        if _lookup(bf, "help_text"):
            parts += (layout.help[0], '<span class="helptext"')
            if _lookup(bf, "auto_id"):
                parts += (' id="', _print(_lookup(bf, "auto_id")), '_helptext"')
            parts += (">", _print(_safe(_lookup(bf, "help_text"))), "</span>", layout.help[1])
        parts.append(layout.after_help)
        if i == last:
            parts += (layout.last[0], *map(_print, hidden_fields), layout.last[1])
        parts.append(layout.row_close)
    parts.append("\n")
    if not fields and not errors:
        parts += ("\n  ", *map(_print, hidden_fields), "\n")
    parts.append("\n")
    return "".join(parts)


def _field(context):
    """django/forms/field.html (BoundField.as_field_group())"""
    bf = context["field"]
    if type(bf) is not _BOUND_FIELD:
        return None
    # From here on, always a result.
    parts = []
    if _lookup(bf, "use_fieldset"):
        parts.append("\n  <fieldset")
        if _lookup(bf, "aria_describedby"):
            parts += (' aria-describedby="', _print(_lookup(bf, "aria_describedby")), '"')
        parts.append(">\n  ")
        if _lookup(bf, "label"):
            parts.append(_print(_lookup(bf, "legend_tag")))
        parts.append("\n")
    else:
        parts.append("\n  ")
        if _lookup(bf, "label"):
            parts.append(_print(_lookup(bf, "label_tag")))
        parts.append("\n")
    parts.append("\n")
    if _lookup(bf, "help_text"):
        parts.append('<div class="helptext"')
        if _lookup(bf, "auto_id"):
            parts += (' id="', _print(_lookup(bf, "auto_id")), '_helptext"')
        parts += (">", _print(_safe(_lookup(bf, "help_text"))), "</div>")
    parts.append("\n")
    parts += (_print(_lookup(bf, "errors")), "\n", _print(bf))
    if _lookup(bf, "use_fieldset"):
        parts.append("</fieldset>")
    parts.append("\n")
    return "".join(parts)


def _safe(v):
    """`v|safe`. (FilterExpression.resolve's is_safe re-marking is a no-op:
    the result is already a SafeString.)"""
    return _STOCK_FILTERS["safe"](v)


def _admin_date(w):
    """admin/widgets/date.html"""
    r = _wrapper(w)
    return None if r is None else f'<p class="date">\n  {r}\n</p>\n'


def _admin_time(w):
    """admin/widgets/time.html"""
    r = _wrapper(w)
    return None if r is None else f'<p class="time">\n  {r}\n</p>\n'


def _admin_split(context):
    """admin/widgets/split_datetime.html (Django 6.0+)"""
    subwidgets = _split_subwidgets(context)
    if subwidgets is None:
        return None
    attrs = context["widget"]["attrs"]
    if type(attrs) is not dict:
        return None
    # {% if widget.attrs.id %}: a missing key is VariableDoesNotExist, i.e. false.
    outer_id = attrs.get("id")
    t = type(outer_id)
    if outer_id is not None and t is not str and t is not SafeString:
        return None
    parts = ['<p class="datetime">\n  <label ']
    for i, raw_label in ((0, context["date_label"]), (1, context["time_label"])):
        sub = subwidgets[i]
        if outer_id:
            sub_attrs = sub.get("attrs")
            if type(sub_attrs) is not dict or "id" not in sub_attrs:
                return None
            sub_id = _text(sub_attrs["id"])
            if sub_id is None:
                return None
            parts += ('for="', sub_id, '"')
        label = _text(raw_label)
        r = _split_include(sub)
        if label is None or r is None:
            return None
        parts += (">", label, "</label> ", r)
        parts.append("<br>\n  <label " if i == 0 else "\n</p>\n")
    return "".join(parts)


def _admin_split_52(context):
    """admin/widgets/split_datetime.html (Django 5.2)"""
    subwidgets = _split_subwidgets(context)
    if subwidgets is None:
        return None
    date_label = _text(context["date_label"])
    time_label = _text(context["time_label"])
    first = _split_include(subwidgets[0])
    second = _split_include(subwidgets[1])
    if date_label is None or time_label is None or first is None or second is None:
        return None
    return f'<p class="datetime">\n  {date_label} {first}<br>\n  {time_label} {second}\n</p>\n'


def _split_subwidgets(context):
    w = context["widget"]
    if type(w) is not dict:
        return None
    subwidgets = w.get("subwidgets")
    if type(subwidgets) is not list or len(subwidgets) < 2:
        return None
    if type(subwidgets[0]) is not dict or type(subwidgets[1]) is not dict:
        return None
    return subwidgets


def _split_include(sub):
    """`{% with widget=sub %}{% include widget.template_name %}{% endwith %}`"""
    sub_template = sub.get("template_name")
    if type(sub_template) is not str or sub_template not in _SPLIT_SUBTEMPLATES:
        return None
    return _wrapper(sub)


_SPLIT_SUBTEMPLATES = (DATE, TIME)
_SPLIT_VARIANTS = {ADMIN_SPLIT_SOURCE: _admin_split, ADMIN_SPLIT_SOURCE_52: _admin_split_52}


def _label_tag(context):
    """django/forms/label.html"""
    use_tag = context["use_tag"]
    if type(use_tag) is not bool:
        return None
    label = _label(context["label"])
    if label is None:
        return None
    if not use_tag:
        return label + "\n"
    tag = _text(context["tag"])
    # Django < 6.1 passes attrs=None for a legend without for=: `None.items`
    # does not resolve, so the attribute loop runs zero times.
    attrs = context["attrs"]
    a = "" if attrs is None else _attrs(attrs)
    if tag is None or a is None:
        return None
    return f"<{tag}{a}>{label}</{tag}>\n"


def _empty_errors(context):
    """errors/list/default.html and ul.html, for an empty ErrorList only:
    `{% if errors %}` is false, so nothing else is evaluated."""
    errors = context["errors"]
    if type(errors) is _ERROR_LIST and type(errors.data) is list and not errors.data:
        return ""
    return None


def _widget(fn):
    return lambda context: fn(context["widget"])


_W = frozenset({"widget"})
_RAW = {
    INPUT: _widget(_input),
    **{f"django/forms/widgets/{w}.html": _widget(_wrapper) for w in WRAPPERS},
    SELECT: _widget(_select),
    TEXTAREA: _widget(_textarea),
    ADMIN_DATE: _widget(_admin_date),
    ADMIN_TIME: _widget(_admin_time),
    ADMIN_SPLIT: _admin_split,
    RADIO: _widget(_multiple_input),
    CHECKBOX_SELECT: _widget(_multiple_input),
    ADMIN_RADIO: _widget(_multiple_input),
    FORM_DIV: _form_div,
    FORM_P: lambda context: _form_rows(context, _P),
    FORM_TABLE: lambda context: _form_rows(context, _TABLE),
    FORM_UL: lambda context: _form_rows(context, _UL),
    FIELD: _field,
    LABEL: _label_tag,
    ERRORS: _empty_errors,
    ERRORS_UL: _empty_errors,
}
_CONTEXT_KEYS = {
    **dict.fromkeys(_RAW, _W),
    ADMIN_SPLIT: frozenset({"widget", "date_label", "time_label"}),
    **{name: _FORM_KEYS for name in (FORM_DIV, FORM_P, FORM_TABLE, FORM_UL)},
    FIELD: frozenset({"field"}),
    LABEL: frozenset({"field", "label", "attrs", "use_tag", "tag"}),
    ERRORS: frozenset({"errors", "error_class"}),
    ERRORS_UL: frozenset({"errors", "error_class"}),
}


# --- values -------------------------------------------------------------------


def _text(v):
    """`{{ v }}` for a str-typed v: localize() and template_localtime() are no-ops."""
    t = type(v)
    if t is str:
        return _escape(v)
    if t is SafeString:
        return str.__str__(v)
    return None


def _is_lazy(v):
    # A lazy proxy the template engine would not call (Variable calls callables).
    return isinstance(v, Promise) and not callable(v)


def _escaped_result(r):
    """conditional_escape() of a formatted result: escaped if str, kept if SafeString."""
    t = type(r)
    if t is str:
        return _escape(r)
    if t is SafeString:
        return str.__str__(r)
    return None


def _label(v):
    """`{{ v }}` for str, SafeString or a lazy string. render_value_in_context()
    leaves a proxy to localize() (a no-op for it), then str()s it."""
    r = _text(v)
    if r is None and _is_lazy(v):
        return _escaped_result(str(v))
    return r


_PLAIN = frozenset({int, float, Decimal, bool, type(None)})


def _attr_value(v):
    """`{{ v|stringformat:'s' }}`: "%s" % v, kept unescaped only if v is SafeData.

    Only types where "%s" % v is plain str(v) and that a template variable
    lookup would not call: exact str/int/float/Decimal/bool/None, SafeString,
    ModelChoiceIteratorValue, and lazy strings (see below).
    """
    t = type(v)
    if t is str:
        return _escape(v)
    if t is SafeString:
        return str.__str__(v)
    if t in _PLAIN:
        return _escape("%s" % (v,))  # noqa: UP031 - exactly what stringformat does
    if t is _MCIV:
        # ModelChoiceField option values. "%s" % v calls v.__str__(); decide on
        # what it returned, as for lazy strings.
        try:
            r = "%s" % (v,)  # noqa: UP031
        except (ValueError, TypeError):  # stringformat swallows these
            return ""
        return _escaped_result(r)
    if _is_lazy(v):
        # A lazy proxy is never SafeData, so stringformat's is_safe does not
        # apply. But "%s" % proxy is whatever proxy.__str__() returned when that
        # is the whole result (CPython returns the lone str object as is): a
        # SafeString for lazy(..., SafeString), which conditional_escape() then
        # leaves alone. So decide on the formatted result's type.
        return _escaped_result("%s" % (v,))  # noqa: UP031
    return None


# --- one-time template resolution check ---------------------------------------


def _verified(renderer, template_name):
    gen = conf._generation  # module attribute read at call time (not a from-import copy)
    cache = renderer.__dict__.get(_VERIFIED_KEY)
    if cache is None or cache[0] != gen:
        cache = (gen, {})
        renderer.__dict__[_VERIFIED_KEY] = cache
    ok = cache[1].get(template_name)
    if ok is None:
        ok = cache[1][template_name] = verify(renderer, template_name)
    return ok


def verify(renderer, template_name):
    """True if rendering template_name with renderer runs Django's bundled chain."""
    chain = _CHAINS.get(template_name)
    if chain is None:
        return False
    try:
        top = renderer.get_template(template_name)
    except Exception:  # noqa: BLE001 - any loader can raise anything: stock renders it
        return False
    if (
        type(top) is not backend_django.Template
        or type(top).render is not _STOCK_BACKEND_TEMPLATE_RENDER
    ):
        return False
    inner = top.template
    if type(inner) is not template_base.Template:
        return False
    engine = inner.engine
    if top.backend.engine is not engine or not _engine_ok(engine):
        return False
    if inner.source != _EXPECTED[template_name]:
        return False
    for sub in chain[1:]:
        # IncludeNode resolves through context.template.engine.select_template().
        try:
            t = engine.get_template(sub)
        except Exception:  # noqa: BLE001 - any loader can raise anything: stock renders it
            return False
        if type(t) is not template_base.Template or t.engine is not engine:
            return False
        if t.source != _EXPECTED[sub]:
            return False
    return True


def _engine_ok(engine):
    if engine.autoescape is not True or engine.string_if_invalid != "":
        return False
    # Verification is cached until conf.generation() moves. Only loaders whose
    # output can't change without a signal may serve the chain: the cached
    # loader (cleared by autoreload's file_changed) and locmem (its templates
    # come from settings). Any other loader re-reads the disk on every render
    # in stock, so an edited file would be missed.
    if any(type(loader) not in _STABLE_LOADERS for loader in engine.template_loaders):
        return False
    filters = {}
    tags = {}
    for lib in engine.template_builtins:
        filters.update(lib.filters)
        tags.update(lib.tags)
    if any(filters.get(k) is not v for k, v in _STOCK_FILTERS.items()):
        return False
    return all(tags.get(k) is v for k, v in _STOCK_TAGS.items())
