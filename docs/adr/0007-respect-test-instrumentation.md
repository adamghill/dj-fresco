# 0007. Widgets go back to templates while the test runner is watching

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
Django's test runner wraps `Template._render` to send `template_rendered`, which
`assertTemplateUsed` relies on. The widget fast path renders no template, so a project's passing
tests could start failing after installing dj-fresco.

## Decision
- When `Template._render` isn't Django's own, widgets render through stock templates.
- `IGNORE_TEST_INSTRUMENTATION` keeps the fast path on under tests. It is off by default.

## Consequences
- A project's tests don't exercise the widget fast path unless it sets that option. Correctness
  there rests on dj-fresco's own tests ([0009](0009-test-against-stock.md)) and the startup
  self-test ([0005](0005-switch-off-when-django-changes.md)).
- Running Django's suite through the fast path needs the option on.
- dj-fresco's own tests don't use pytest-django's setup, which would switch widgets off.
