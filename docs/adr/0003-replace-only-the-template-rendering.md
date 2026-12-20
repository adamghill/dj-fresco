# 0003. Replace only a widget's template rendering, and only for Django's exact template source

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4), extended to `as_p()`, `as_table()` and `as_ul()` in [`b3ef04f`](https://github.com/adamghill/dj-fresco/commit/b3ef04f) ([#1](https://github.com/adamghill/dj-fresco/pull/1))

## Context
`Widget.render()` is `get_context()` followed by a template. For a checkbox that template is a
chain of three (`checkbox.html`, `input.html`, `attrs.html`), and a `<select>` includes one per
option. A 100-row admin changelist renders 300 input-widget templates. Projects override both
halves: `get_context()` in widget subclasses, and single templates such as `attrs.html`.

## Decision
- `get_context()` still runs, whether it is Django's or a subclass's. Only the template is
  replaced, by Python that builds the same string.
- The fast path runs only if every template in the chain resolves to exactly the source Django
  ships, on an engine with stock settings, loaders and tags. Comparing the source, not the
  name or path, means overriding `attrs.html` alone is enough to fall back.
- The result is remembered per renderer and template name, and checked again after a settings
  change or a template edit under autoreload.
- For form layouts, every structural check runs before any method is called. A form never falls
  back after its widgets have rendered, so no query runs twice.

## Consequences
- `TextInput.render` went from 35.8 to 2.2 µs and `CheckboxInput.render` from 40.4 to 2.4 µs.
- dj-fresco carries a copy of each template's source, with a variant where Django versions
  differ. Each Django release needs them compared again ([0005](0005-switch-off-when-django-changes.md)).
- Loaders that re-read files on every render can't be trusted between checks, so only the
  cached and locmem loaders qualify.
- Jinja2, custom renderers and any overridden template render at stock speed.
