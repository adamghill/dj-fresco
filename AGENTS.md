# AGENTS.md

dj-fresco makes Django's UI layer faster: widget rendering, `dateformat`, number localisation.
It does this without replacing the template engine. **The one rule: output must be
byte-identical to stock Django.** That covers the same HTML, the same `SafeString`-ness and the same
exceptions. Anything the fast path can't prove identical falls back to stock. A fast path that
guesses wrong is a correctness bug, not a performance bug. Sibling project: `../dj-mint` (same
conventions).

Decisions are in `docs/adr/` (index: `docs/adr/README.md`). Check it for rejected ideas before
proposing a new approach; a new decision, or a rejected or deferred idea, gets an ADR.

Conventions: `../django-lib-conventions/docs/conventions.md`, plus dj-overdrive's layer (`../dj-overdrive/docs/conventions.md`), which is stricter.

**Scope: leave the engine to django-rusty-templates.**
[django-rusty-templates](https://github.com/LilyFirefly/django-rusty-templates) is reimplementing
the Django template language in Rust. Don't compete with it or re-implement it here: no
alternative template engine, no template-to-Python compiler, no Python copies of arbitrary
templates' tags and filters. dj-fresco covers the pieces Django itself renders (bundled form
templates, `dateformat`, number localisation). Targeted, byte-identical speedups to Django's own
engine are in scope only when they help users who stay on it, and dj-fresco must keep working
unchanged when rusty is the `TEMPLATES` backend (the README's "Use it with django-rusty-templates"
section records what was verified).

Tried and rejected (re-measure before retrying): a `Variable._resolve_lookup` that skips the
raise/catch for objects without `__getitem__`. It is 30-40% faster per attribute lookup in
isolation, but real pages (allauth, crispy, tables2, admin) showed no gain: most lookups hit
the context, dicts or `BoundField`. It would also copy a core function that differs in 5.2.

Prototyped on dj-overdrive's eight admin pages (2026-12-18), each alone on top of the other fast
paths, and not built:

- Copying form fields and widgets without `copy.copy` (`__deepcopy__`): 1.00-1.03x.
- `RelatedFieldWidgetWrapper` without its template: 1.00-1.02x. There are only a few per page.
- Caching the admin's yes/no icons: 1.04-1.09x on lists with boolean columns, nothing elsewhere.
  The cache would have to follow the static files storage.
- A type-keyed `display_for_field`: 1.03-1.09x on changelists. It copies admin code that differs
  between 5.2, 6.0 and 6.1.
- Replacing `format_html()` as well: about 100 ns a call once the functions it calls are fast.

## Commands

```bash
just sync                     # .venv with the dev group (latest Django) + prek's git hook
just test                     # pytest tests/unit, ~25s: differential + fuzz, in-memory SQLite
just fuzz                     # HYPOTHESIS_PROFILE=thorough: 50x examples (helpers.examples())
just mutations [M1 D3 ...]    # ci/mutation_check.py: reintroduce known bugs, all must be killed
just bench [--quick]          # tests/bench/bench.py: stock vs fast, same process, outputs checked equal
just bench-engines-setup      # the other template engines, a venv each in .cache/engines/ (builds two from source)
just bench-engines            # tests/bench/engines.py: stock vs dj-fresco vs those engines, outputs checked
just matrix [-s tests-3.13]   # the python x django matrix via nox + uv
just lint                     # ruff check + format --check; `just fmt` fixes
just type                     # ty on src/ (tests are left out)
just check                    # lint + type + test: run before you commit
just build                    # sdist and wheel into dist/
just test-django-suite [mods] # Django's own suite with dj_fresco installed (ci/djfresco_sqlite.py)
```

Release: bump `version` in `pyproject.toml` (the only place it lives), then push a `vX.Y.Z` tag;
`.github/workflows/release.yml` publishes to PyPI with trusted publishing.

- Benchmarks: run with `env -u PYTHONDONTWRITEBYTECODE` after `compileall`; `just bench` does both.
- `tests/unit` and `tests/bench` configure Django differently, so run them as separate invocations.
- pytest-django is disabled (`-p no:django`). Its session setup instruments `Template._render`, which
  switches the widget path off. `tests/testapp/settings.py::configure()` sets Django up.
- Matrix: Django 5.2 / 6.0 / 6.1 all pass `tests/unit` (throwaway venvs; `PYTHONPATH=src`).
- Django suite: `ci/djfresco_sqlite.py` calls `install()` from the settings module, with
  `ignore_test_instrumentation=True` so that widgets stay on the fast path under the runner.
  Set `DJ_FRESCO_RESPECT_INSTRUMENTATION=1` for the default behaviour. Parallel runs need `tblib`.

## Layout

`src/dj_fresco/`: `__init__.py` (install/uninstall/stats, the uninstall sweep), `apps.py`,
`conf.py` (settings, `generation()`, `TESTED_DJANGO`), `selfcheck.py` (startup self-test),
`checks.py` (system checks W001–W004), `patching.py` (in-place patches with exact restore), `widgets.py`,
`dates.py`, `numbers.py`, `escaping.py`, `row_links.py`, `text.py`. Tests: `tests/unit/helpers.py` (`stock()`,
`assert_same_as_stock`, spies), `tests/testapp/` (Item/Category, admin, `items.html`).

## Invariants

- **Tests compare against stock, never hand-written strings.** Use `assert_same_as_stock` / `with stock():` /
  `helpers.outcome` (it compares the value *and* its type, so `SafeString` vs `str` counts, and exceptions count too).
- **Every fast path needs a spy test that it actually ran.** Use `count_template_renders()`,
  `count_stock_dateformat()` or `count_stock_numberformat()`. Correct output can come from a silent fallback.
- **Every fallback guard needs a test that fails without it, and a mutation in `ci/mutation_check.py`.**
  First drafts of the `items`, lazy-escaping, instrumentation, generation, str-subclass and uninstall
  tests all passed *with the bug present*. The test went through another guard, or used a value where
  the bug was invisible.
- **Exact types only.** Use `type(x) is str`, never `isinstance(x, str)`: a subclass can override
  `__str__`/fields. Classify by what the *template engine* would do: `Variable` calls callables,
  `widget.attrs.items` prefers a dict key, `stringformat` is `"%s" % v` and keeps `SafeData` safe.
- **`"%s" % x` returns `x.__str__()`'s object when it is the whole result.** So
  `"%s" % lazy(f, SafeString)()` is a `SafeString`, and stock leaves it unescaped. The differential
  tests found this; it is pinned in `test_lazy_safestring_attr_is_not_escaped`. Decide on the
  *formatted result's* type.
- **Widget verification is by template source and engine config, stamped with `conf.generation()`.**
  `setting_changed` and `autoreload.file_changed` bump the generation. The receivers are connected in
  `install()`, not `AppConfig.ready()`, because install can run without the app in INSTALLED_APPS.
- **Read `conf._generation` / `formats._format_cache` via the module at call time.** Never use
  `from x import _name`: Django rebinds `_format_cache` in `reset_format_cache()`.
- **Respect mocks.** `number_format` re-checks `formats.get_format is STOCK`: tests mock it, and stock
  code reads it as a module global.
- **Replacements must be stock when off.** Each replacement checks its module's `_ON` flag. `uninstall()`
  restores the patch records, then sweeps modules imported since `install()` for names bound to replacements.
- Caches are bounded (`dates._PLANS` evicts the oldest tenth at 1024). They hold format strings and
  separators only, never request data.
- `dates` must call `get_default_timezone()` for naive datetimes, as stock's constructor does, so that
  exceptions match. Timezone characters (`e I O T Z r`) always go to stock.

## Supporting a new Django release

Run `tests/unit` and `just test-django-suite` on it, diff every source in `widgets._SOURCES`
against its bundled templates, and re-audit the list below. Then add it to `conf.TESTED_DJANGO`.

- **Every fast path needs a self-test case.** `selfcheck._widget_cases` must render every
  template in `widgets.TEMPLATES` (`test_self_test_covers_every_fast_template` enforces it).
  New date/number fast paths need cases in `_date_cases`/`_number_cases`.

## Django internals this depends on (re-audit every Django release)

These are the bundled template sources in `widgets._SOURCES` (a tuple lists per-version variants,
e.g. 5.2's `split_datetime.html`). `enable()` compares them with the files on disk and switches off
each include chain with a mismatch. Diff every one against a new Django release. Also re-audit:

- the `IncludeNode` resolution through `context.template.engine`;
- `FilterExpression.resolve` + `render_value_in_context` semantics for `{{ x }}` and `|stringformat`;
- `BaseRenderer.render`'s `.strip()`;
- `DateFormat`/`TimeFormat` methods (the `%02d` field table in `dates._FIELDS`);
- `numberformat.format`;
- `escape`, `conditional_escape` and `mark_safe`, and that `conditional_escape` and `format_html` look
  the others up in `django.utils.html`;
- `Truncator._text_chars`, `calculate_truncate_chars_length` and `add_truncation_text`;
- `instrumented_test_render`;
- `RenderableMixin`'s `__str__ = render` / `__html__ = render` class-body binding (all three are patched);
- `ChoiceWidget.optgroups`/`create_option` output shape, `ModelChoiceIteratorValue.__eq__`/`__str__`,
  and `ErrorList.__len__` (decides `{% if errors %}`);
- `Variable._resolve_lookup` (key before attribute, the callable rules) as mirrored by
  `widgets._lookup`, `Form.get_context()`'s keys, and `BoundField.label_tag`'s `attrs`
  (`None` before 6.1).
