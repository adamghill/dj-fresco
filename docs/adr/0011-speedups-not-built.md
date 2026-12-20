# 0011. Speedups measured and not built

Status: Rejected · 2026-12-18/19 · the first in [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4), row links on an unpushed branch, the rest in [#2](https://github.com/adamghill/dj-fresco/pull/2) (open)

## Context
Each of these was prototyped and measured. They are listed so that nobody builds them again
without new numbers. The factors are for whole admin pages, on top of the other fast paths.

## Decision
- **`Variable._resolve_lookup` without the raise and catch for objects that have no
  `__getitem__`:** 30 to 40% faster per lookup alone, but no gain on real pages (allauth, crispy,
  tables2, admin). Most lookups hit the context, dicts or `BoundField`. It also copies a core
  function that differs in Django 5.2.
- **Copying form fields and widgets without `copy.copy`:** 1.00x to 1.03x.
- **`RelatedFieldWidgetWrapper` without its template:** 1.00x to 1.02x. A page has only a few.
- **Caching the admin's yes/no icons:** 1.04x to 1.09x on lists with boolean columns, nothing
  elsewhere. The cache would have to follow the static files storage.
- **`display_for_field` chosen by field type:** 1.03x to 1.09x on changelists, but it copies admin
  code that differs between Django 5.2, 6.0 and 6.1.
- **Replacing `format_html()`:** about 100 ns a call once the functions it calls are fast
  ([0010](0010-escaping-skips-the-lazy-check.md)).
- **A faster `reverse()` and `add_preserved_filters()` (changelist row links), 2026-12-19:** 1.05x to
  1.07x on three of four changelists, 1.01x on the fourth, nothing on form pages. `reverse()` is 1.13x to 1.18x
  faster when the shortcut applies, but 0.67x to 0.75x when it falls back (URLs that need quoting,
  custom converters, default arguments), which breaks "never slower than stock". The admin half
  alone gives 1.02x to 1.04x. The prototype matched stock in Django's own suite; it is on the
  local branch `row-links`, not pushed. A narrower design that leaves `reverse()` alone replaced it:
  [0013](0013-build-admin-row-links-from-the-first.md).

## Consequences
- Measure again if Django's code changes, or if a profile of a real page points at one of these.
