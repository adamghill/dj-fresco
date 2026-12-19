# 0001. Speed up what Django renders itself; leave the template engine alone

Status: Accepted · 2026-12-18, measured again 2026-12-19 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
Much of the time in a Django page goes to the UI layer, and the template engine is the obvious
target. Two projects already reimplement the template language in Rust, as a `TEMPLATES` backend
with the same import name:

- [LilyFirefly/django-rusty-templates](https://github.com/LilyFirefly/django-rusty-templates),
  the original.
- [jefftriplett/django-rusty-templates-agentic](https://github.com/jefftriplett/django-rusty-templates-agentic),
  a fork of it that covers all of Django's built-in tags and filters, and custom tags.

## Decision
- dj-fresco covers the pieces Django renders itself: its bundled form templates, `dateformat`
  and number localisation.
- No alternative engine, no template-to-Python compiler, and no Python copies of the tags and
  filters in projects' own templates.
- A targeted speedup to Django's engine, or to a function it calls, is in scope only if it is
  byte-identical ([0002](0002-identical-or-stock.md)) and helps people who stay on that engine.
- dj-fresco must keep working unchanged with either project as the `TEMPLATES` backend.

## Results as of 2026-12-19
Both projects are changing quickly, so measure again before relying on these.

Versions: LilyFirefly/django-rusty-templates at
[`a92fc82`](https://github.com/LilyFirefly/django-rusty-templates/commit/a92fc82), built from
source; jefftriplett/django-rusty-templates-agentic 2026.12.2 from PyPI; dj-fresco with
[#2](https://github.com/adamghill/dj-fresco/pull/2). Django 6.1.4, Python 3.14.2, SQLite in memory,
Apple M1 Pro. Best times, in ms per page:

| page | stock Django | dj-fresco | LilyFirefly/django-rusty-templates | jefftriplett/django-rusty-templates-agentic | jefftriplett/django-rusty-templates-agentic + dj-fresco |
|---|---:|---:|---:|---:|---:|
| ordinary page, 50 rows (no forms) | 1.55 | 1.21 | 0.71 | 0.37 | not run |
| admin index | 1.71 | 1.64 | fails | 1.40 | 1.38 |
| book changelist (100 rows, `list_editable`) | 53.67 | 27.02 | fails | 51.35 | 25.11 |
| book changelist, filtered + search | 13.29 | 9.24 | fails | 11.79 | 7.65 |
| book change form (10 inline reviews) | 22.37 | 10.32 | fails | 17.54 | 8.50 |
| book add form | 12.66 | 6.60 | fails | 11.48 | 6.38 |
| author changelist (100 rows) | 14.47 | 7.58 | fails | 13.07 | 6.53 |
| user changelist | 10.05 | 6.52 | fails | 8.77 | 5.49 |
| user change form | 8.41 | 5.77 | fails | 7.08 | 4.90 |

- LilyFirefly/django-rusty-templates fails on the admin with `NotImplementedError: not yet
  implemented: Fully custom tag`.
- jefftriplett/django-rusty-templates-agentic gave the same HTML as stock on all eight admin pages,
  with and without dj-fresco. Django's own test suite was not run against it.
- Nothing is parsed when a cached template renders. `{{ o.a }}` takes about 1.3 µs on Django's
  engine: 0.6 µs escaping, 0.4 µs finding the value, 0.3 µs passing it between layers. In
  jefftriplett/django-rusty-templates-agentic it takes about 0.08 µs.

## Consequences
- The Rust engines speed up running a template, and dj-fresco speeds up forms and the admin's
  Python code. On every admin page measured, jefftriplett/django-rusty-templates-agentic and
  dj-fresco together were the fastest.
- Forms render through Django's form renderer, which has its own Django engine, so dj-fresco
  speeds them up whichever backend renders the page. With `TemplatesSetting`, form templates go
  through the `TEMPLATES` backend instead, so under a Rust engine dj-fresco falls back.
- On Django's engine, pages that are mostly the project's own template code gain little.

## Alternatives considered
- Compiling templates to Python, or another engine: that is the job of the two projects above,
  and it would mean matching every tag and filter a project can use.
