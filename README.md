# dj-fresco

[![PyPI](https://img.shields.io/pypi/v/dj-fresco)](https://pypi.org/project/dj-fresco/)

Faster rendering for Django's UI layer, with output byte-identical to stock Django.

dj-fresco does **not** replace the template engine. It patches a few hot pieces in place:
rendering of the built-in form widgets, labels and empty error lists, `dateformat`, and number localisation. Your existing templates, forms and admin
get faster without code changes.

## Getting started

```bash
pip install dj-fresco      # or: uv add dj-fresco
```

```python
INSTALLED_APPS = [
    ...,
    "dj_fresco",
]
```

That's the only setup. Each fast path can be turned off: see [Switches](#switches).

**Alpha.** CI runs the tests on Python 3.11 to 3.14 with Django 5.2, 6.0 and 6.1. With
dj-fresco installed, Django's own test suite has no failures that stock doesn't also have, on
5.2.20, 6.0.11 and 6.1.4.

## The identity contract

The output must be **byte-identical** to stock Django: the same HTML, the same
`SafeString`-ness, the same exceptions. Any case the fast path cannot prove identical
goes to the stock implementation. A fast path that guesses wrong is a correctness bug,
not a performance bug.

Tests never compare against hand-written strings. Every test runs the same call with
dj-fresco installed and with it uninstalled (`helpers.assert_same_as_stock`), and
Hypothesis drives the same differential check with random attrs, values, format strings,
time zones and languages. Every guard has a mutation check (`ci/mutation_check.py`): a known-bad
variant of the code that the tests must catch.

## What is fast, and when it falls back

### 1. Form rendering (`WIDGETS`)

`Widget.render()` for:

- the `<input>` family (`TextInput`, `NumberInput`, `EmailInput`, `URLInput`, `ColorInput`,
  `SearchInput`, `TelInput`, `PasswordInput`, `HiddenInput`, `DateInput`, `DateTimeInput`,
  `TimeInput`, `CheckboxInput`). The admin's per-row action checkbox is a `CheckboxInput`;
- `Select`, `SelectMultiple`, `NullBooleanSelect`, the admin's `FilteredSelectMultiple`, and
  `ModelChoiceField`/`ModelMultipleChoiceField` selects, including grouped choices;
- `Textarea`;
- `RadioSelect`, `CheckboxSelectMultiple` and the admin's `AdminRadioSelect` (`radio_fields`),
  including `ModelChoiceField` radios;
- the admin's `AdminDateWidget`, `AdminTimeWidget` and `AdminSplitDateTime` (both the Django
  5.2 and the 6.0+ `split_datetime.html`);

and any subclass whose `template_name` is one of these. Also `RenderableMixin.render`
(and its `__str__`/`__html__`) for:

- the form layouts: `{{ form }}`, `form.as_div()`, `form.render()` (`div.html`),
  `form.as_p()`/`as_table()`/`as_ul()` (`p.html`, `table.html`, `ul.html`; django-allauth
  uses `as_p`) and `{{ field.as_field_group }}` (`field.html`). These print `BoundField`s, error
  lists and method results through Django's own `render_value_in_context()`, so whatever those
  return is printed exactly as stock prints it;
- `BoundField.label_tag()`/`legend_tag()` (`django/forms/label.html`);
- an **empty** `ErrorList` (`str(form.errors["x"])`, `as_ul()`). A non-empty error list
  renders through templates.

`get_context()` still runs: it is stock code, or your subclass's code (`optgroups`,
`create_option`, `format_value`, ...). Only the template chain (for example
`checkbox.html -> input.html -> attrs.html`, or `select.html -> select_option.html` per
option) is replaced by building the string directly, newlines included, followed by the
renderer's `.strip()`. The fast path falls back to stock rendering when any of these holds:

- The renderer isn't exactly `django.forms.renderers.DjangoTemplates` or `TemplatesSetting`,
  or it overrides `render`/`get_template`. Jinja2 and custom renderers render through their own templates.
- Any template in the include chain doesn't resolve to a template whose **source** is exactly
  Django's bundled source. So a project override of `attrs.html` alone also falls back.
- The engine doesn't have `autoescape=True`, has a `string_if_invalid`, uses a loader other
  than the cached or locmem loader, or doesn't use Django's own
  `include`/`for`/`if`/`with`/`stringformat`.
- `Template._render` has been wrapped. The test runner wraps it to send `template_rendered`,
  so `assertTemplateUsed` keeps seeing widget templates. To keep the fast path on under tests,
  set `IGNORE_TEST_INSTRUMENTATION`.
- The widget overrides `_render`, or the context has keys other than the ones stock builds
  for that template (`{"widget": {...}}` for most). For example, an extra top-level `False`
  key would change `{% if value is not False %}`.
- `attrs` has an `"items"` key. The template's `widget.attrs.items` looks up that key
  before it calls the dict method.
- An attribute name, the input type or the widget name isn't a `str`/`SafeString`.
- An attribute or option value isn't an exact `str`, `SafeString`, `int`, `float`, `Decimal`,
  `bool`, `None`, `ModelChoiceIteratorValue` or lazy string. This excludes callables (the
  template calls them), lists, tuples, `str` subclasses and so on.
- A printed label (option label, optgroup name, `<label>` text, `Textarea` value) isn't a
  `str`, `SafeString` or lazy string. Numbers would be localised (`1,000`), so they fall back.
- An option's `template_name` isn't the bundled option template, or a split date-time
  subwidget's isn't `date.html`/`time.html`. Optgroups that aren't 3-tuples, options that
  aren't dicts, and `ErrorList` subclasses also fall back.
- In the form layout: a field's `BoundField` isn't exactly `django.forms.BoundField` (the
  template engine tries `field["css_classes"]` before the attribute, and a subclass may
  answer), or `Form.get_context()` returns keys other than stock's. `as_p()`, `as_table()` and
  `as_ul()` also fall back when a field's error list is callable (their templates print it). The
  layout looks values up the way the engine does: attribute, then a call if callable (`alters_data` and
  `do_not_call_in_templates` respected); an exception with `silent_variable_failure`
  prints `""`. All structural checks run before any method is called, so a form never
  falls back after its widgets have rendered (no doubled queries).

The template and engine checks run once per renderer and template name. They are redone after
every `setting_changed` and every autoreload `file_changed`.

`ClearableFileInput`, `MultiWidget`/`SplitDateTimeWidget` outside the admin, the admin's
`RelatedFieldWidgetWrapper` and `AdminURLFieldWidget`, iterating a radio field's subwidgets
(`{% for radio in form.pick %}`), formset management
forms' layout and the admin's fieldset templates still render through templates.

### 2. Date formatting (`DATES`)

`django.utils.dateformat.format`/`time_format` compile each format string once into a single
`%`-format over the value's fields. The `date`/`time` filters, `formats.date_format`,
`localize(datetime)` and the admin's date columns all use them. Tokenisation uses Django's
own regexes. Name characters (`F`, `D`, `N`, `P`, `a`, ...) call Django's own methods, so
translations are untouched. These cases fall back to stock:

- Timezone characters `e I O T Z r`.
- Values that aren't exactly `datetime`/`date`/`time`. Subclasses can override fields.
- Aware datetimes whose `tzinfo` isn't exactly `datetime.timezone` or `ZoneInfo`.
- A `date` with a time character. Stock raises `TypeError`; the fallback raises the same error.
- A lazy or non-`str` format string.

For naive datetimes `get_default_timezone()` is still called, so an invalid `TIME_ZONE`
raises exactly as stock does.

### 3. Number localisation (`NUMBERS`)

`formats.number_format` reads the three separators straight from Django's
`_format_cache`. That is the lookup `get_format()` ends in. When the cache has no entry,
stock runs and fills it. `numberformat.format` takes a direct path for exact
`Decimal`/`float`/`int`; the algorithm is stock's, step for step, with the cutoff `Decimal`
cached and digits grouped by slicing. Non-finite values, exponent floats and huge values all go to stock.
The gain here is small.

### 4. Escaping (`ESCAPING`)

`escape()`, `conditional_escape()` and `mark_safe()` return straight away for a plain `str` or a
`SafeString`. Stock checks every argument for lazy strings first, which takes longer than the
escaping. `format_html()`, `{{ variables }}` in templates and the admin's changelist cells all
call these. The escaping itself is still Python's `html.escape()`. Other types (lazy strings, `str`
subclasses, objects with `__html__`, numbers, `None`) follow stock's own steps, without its slower
check for lazy strings.

Only Django's own modules are rebound. Code that ran `from django.utils.html import escape`
before dj-fresco was installed keeps stock's function.

### 5. Truncating text (`TEXT`)

`Truncator.chars()`, which `{{ text|truncatechars:80 }}` calls, counts an ASCII string with `len()`
and cuts it with a slice. Stock checks each character in turn, because combining characters don't
count towards the length; ASCII has none. The "…" suffix, its translations and custom suffixes
are still worked out by Django's own functions. Text with any non-ASCII character goes to stock,
and so do `truncatechars_html` and `truncatewords`.

### 6. Admin row links (`ROW_LINKS`)

Every row of an admin list links to its change page, and stock calls `reverse()` for each link.
`ChangeList.url_for_result()` now works out the text before and after the key once, then puts
each row's key between them. `reverse()` and `{% url %}` aren't touched.

This applies to non-negative integer keys when the change page's URL is a `path()` with one of
Django's `int`, `str`, `slug` or `path` converters, as it is in a stock admin. Other keys (text,
UUIDs), other URL patterns and a replaced `reverse` go to `reverse()` as before. An admin that
overrides `url_for_result()` keeps its own version.

## Switches

```python
DJ_FRESCO = {
    "ENABLED": True,      # False: nothing is patched (the app is a no-op)
    "WIDGETS": True,
    "DATES": True,
    "NUMBERS": True,
    "ESCAPING": True,
    "TEXT": True,
    "ROW_LINKS": True,
    "IGNORE_TEST_INSTRUMENTATION": False,
    "ALLOW_UNTESTED_DJANGO": False,  # True: switch on under an untested Django version
}
```

You can also call `dj_fresco.install(features=..., ignore_test_instrumentation=...,
allow_untested_django=...)`, `dj_fresco.uninstall()`, `dj_fresco.run_self_test()` and
`dj_fresco.stats()` directly.

`uninstall()` restores every patched attribute exactly. It also rebinds names that modules
imported later picked up from a patched module.

## Safety nets

The fast paths copy what Django's templates and a few Django functions do. Three checks
keep that copy from going stale silently:

- **Template sources.** At install, each bundled template the fast path replaces is compared
  with the source it was written against. A template that differs (a new Django release, a
  security fix) switches off the fast paths that include it.
- **Django version.** dj-fresco only switches on under the Django minor versions it was
  tested with (`conf.TESTED_DJANGO`: 5.2, 6.0, 6.1). Under any other version nothing is
  patched unless `ALLOW_UNTESTED_DJANGO` is set. Patch releases are allowed.
- **Startup self-test.** Once the app registry is ready, each feature renders a fixed set of
  cases (every fast-path template, every date format character, a spread of numbers) with
  the fast path and with stock Django. A feature whose output differs is switched off for the
  life of the process. This catches a patch release changing Python behaviour that the fast
  paths copy. It takes about 15 ms, once per process. It runs from `AppConfig.ready()`; if you
  call `install()` from a settings module without the app in `INSTALLED_APPS`, call
  `dj_fresco.run_self_test()` once apps are loaded.

`manage.py check` (and runserver) reports anything that is switched off, as warnings:

| id | meaning |
|---|---|
| `dj_fresco.W001` | untested Django version: nothing is patched |
| `dj_fresco.W002` | a feature differed from stock in the self-test and is off (please report it) |
| `dj_fresco.W003` | widgets are off, e.g. a bundled template differs from the known source |
| `dj_fresco.W004` | your configuration makes widgets render through stock templates, e.g. a loader other than the cached loader |

Silence any of them with `SILENCED_SYSTEM_CHECKS`.

## Measured results

Measured on an Apple Silicon Mac with Python 3.14.2 and Django 6.1.4: SQLite in memory,
`DEBUG=False`, cached template loader, superuser, no LocaleMiddleware. Each number is the
best of 7 rounds, stock and fast in the same process (`just bench`), and each pair's outputs
were checked equal.

| workload | stock | dj-fresco | speedup |
|---|---:|---:|---:|
| admin changelist, 100 rows, 4 columns (full request) | 18.1 ms | 10.7 ms | 1.70x |
| template: 50 rows `id name price created\|date:"Y-m-d H:i"` | 1064 µs | 636 µs | 1.67x |
| template: same 50 rows without the date | 406 µs | 339 µs | 1.20x |
| `CheckboxInput.render` (admin action checkbox) | 40.4 µs | 2.4 µs | 16.7x |
| `TextInput.render` | 35.8 µs | 2.2 µs | 16.2x |
| `dateformat.format(dt, "Y-m-d H:i")` | 6.29 µs | 0.63 µs | 10.0x |
| `formats.date_format(dt, "Y-m-d H:i")` (the `date` filter) | 7.12 µs | 1.28 µs | 5.6x |
| `localize(datetime)` (DATETIME_FORMAT, translated names) | 8.32 µs | 3.65 µs | 2.3x |
| `localize(Decimal)` | 1.97 µs | 1.62 µs | 1.2x |
| `number_format(Decimal, 2)` | 2.16 µs | 1.71 µs | 1.3x |
| `format_html("<td{}>{}</td>", ...)` (an admin table cell) | 1.87 µs | 1.05 µs | 1.8x |
| `Truncator(text).chars(80)`, 360 ASCII characters | 8.36 µs | 4.88 µs | 1.7x |

These timings, taken before `ESCAPING` was added, give the other features' share of the changelist, in
ms per request:

| configuration | ms per request |
|---|---:|
| stock | 17.1 |
| `WIDGETS` only | 11.8 |
| `DATES` only | 16.4 |
| `NUMBERS` only | 17.0 |
| `WIDGETS`, `DATES` and `NUMBERS` | 11.4 |

With `WIDGETS` on, the changelist renders no input-widget templates at all. Stock renders 300
per request. The rest of the request time is spread thinly across Django's admin code (`items_for_result`,
`lookup_field`, `format_html`, URL reversing).

### Why there is no Rust

dj-mint uses Rust because hydrating rows costs a lot of computation per row. Here the work left after
the Python fast paths is mostly dispatch, not computation. A compiled format function takes about 0.3 µs
per date. A widget's string building takes about 1 µs, and most of that is the checks and stock
`get_context()`. The rest of the per-date cost in a template is the template engine itself
(`FilterExpression.resolve`, `template_localtime`), plus two `asgiref.Local` lookups
(`get_current_timezone`, `get_language`). Without an active translation, `get_language()` takes about
1 µs on its own because `asgiref.Local` raises internally. Rust would not shrink any of those
costs, so the extension was not added.

### Use it with django-rusty-templates

For faster rendering of *all* templates, look at
[django-rusty-templates](https://github.com/LilyFirefly/django-rusty-templates): an
experimental reimplementation of the Django template language in Rust, used as a `TEMPLATES`
backend. dj-fresco doesn't try to do that job, and the two don't interfere with each other:

- Rusty renders your page templates: 4.5x on a plain 50-row table, where dj-fresco gives 1.1x.
- Forms still render through Django's form renderer, which has its own Django template engine
  (the default `FORM_RENDERER`). dj-fresco speeds those up as usual: a rusty page containing a
  form rendered in 505 µs with dj-fresco installed and 1578 µs without.
- Output is byte-identical with and without dj-fresco, with rusty as the page engine, under both
  the default form renderer and `TemplatesSetting`. With `TemplatesSetting`, form templates go
  through rusty, so dj-fresco falls back to stock there; rusty can't render Django's bundled
  form templates yet.

### Compared with other template engines

As of 2026-12-20, with Django 6.1.4 and Python 3.14.2 on an Apple M1 Pro. Times are the best of 18
rounds over two runs, in ms. The runs differed by up to about 8%. These projects change quickly, so run
`just bench-engines-setup` and `just bench-engines` for current numbers.

| engine | 8-field form | admin list, 100 rows | admin list, editable, 50 rows | admin form with inlines | ordinary page, 50 rows |
|---|---:|---:|---:|---:|---:|
| stock Django | 1.30 | 16.6 | 57.8 | 12.8 | 1.37 |
| dj-fresco | 0.26 | 8.9 | 21.7 | 7.3 | 1.01 |
| [LilyFirefly/django-rusty-templates](https://github.com/LilyFirefly/django-rusty-templates) | fails | fails | fails | fails | 0.73 |
| [jefftriplett/django-rusty-templates-agentic](https://github.com/jefftriplett/django-rusty-templates-agentic) | 0.42 | 14.1 | 43.8 | 9.3 | 0.38 |
| jefftriplett/django-rusty-templates-agentic + dj-fresco | 0.27 | 7.8 | 21.0 | 6.2 | 0.39 |
| [oliverhaas/django-templates-cythonized](https://github.com/oliverhaas/django-templates-cythonized) | 0.48 | 10.9 | 26.4 | 7.9 | 0.88 |
| oliverhaas/django-templates-cythonized + dj-fresco | 0.27 | 7.9 | 21.2 | 7.2 | 0.69 |
| [pallets/jinja](https://github.com/pallets/jinja), templates rewritten | | | | | 0.99 |
| [mitsuhiko/minijinja](https://github.com/mitsuhiko/minijinja), templates rewritten | | | | | 0.91 |

- The HTML equals stock's in every case that renders. LilyFirefly/django-rusty-templates doesn't
  support custom tags, `{% with %}` or `stringformat` yet, which forms and the admin need.
- Alone, oliverhaas/django-templates-cythonized also uses its own form renderer, and
  jefftriplett/django-rusty-templates-agentic renders forms through `TemplatesSetting`. With
  dj-fresco, forms use Django's default renderer.
- Versions: LilyFirefly/django-rusty-templates `a92fc82`,
  jefftriplett/django-rusty-templates-agentic 2026.12.2,
  oliverhaas/django-templates-cythonized `f7b8d37`, pallets/jinja 3.1.6, mitsuhiko/minijinja 3.1.0.

## Known limitations and risks

- The self-test proves its own cases only. A Django change that alters output only for
  unusual inputs (a type or format the cases don't use) is not caught at startup; the unit
  tests and the release audit in AGENTS.md are what cover it.
- These classes or functions are not watched after `install()`: monkeypatching
  `DateFormat`/`TimeFormat` methods, `IncludeNode`/`ForNode`/`render_value_in_context`, or
  `BaseRenderer` subclasses. The widget path re-checks the renderer class's
  `render`/`get_template` and `Template._render` on every call; the rest is assumed stock.
- The widget path reads `self.template_name` once before `get_context()` to decide
  eligibility, then again after it, as stock does. A `template_name` property with side
  effects would see an extra read.
- Template verification is keyed on a generation counter that moves on `setting_changed`
  and `autoreload.file_changed`. The widget fast path only runs when every loader on the
  engine is Django's cached loader or the locmem loader, whose output can't change without
  one of those signals. With any other loader (for example `loaders` configured explicitly
  without the cached loader), stock re-reads the file on every render, so widgets fall back
  to stock at stock speed. Calling `cached.Loader.reset()` by hand without
  `file_changed` is still not noticed.
- Not covered yet: `ClearableFileInput`, `MultiWidget`, the admin's related-object wrapper,
  non-empty error lists, the Jinja2 renderer, and `floatformat`.

## License

MIT
