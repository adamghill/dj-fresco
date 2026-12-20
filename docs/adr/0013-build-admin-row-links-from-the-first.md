# 0013. Build admin row links from the first one

Status: Prototype · 2026-12-19 · [#5](https://github.com/adamghill/dj-fresco/pull/5) (draft, on top of [#2](https://github.com/adamghill/dj-fresco/pull/2)), branch [`admin-row-links`](https://github.com/adamghill/dj-fresco/tree/admin-row-links)

## Context
An admin list calls `reverse()` for every row's link, though only the key differs. A faster
`reverse()` was rejected ([0011](0011-speedups-not-built.md)) because calls that fell back were
slower than stock.

## Decision
- Patch only `ChangeList.url_for_result()`. `reverse()` and `{% url %}` aren't touched.
- Keep the text before and after the key, per URLconf, script prefix, language, site and model.
  Put each non-negative integer key between them.
- Keep it only if the URL's regex is exactly fixed text around one of Django's `int`, `str`, `slug`
  or `path` converters, so that every such key matches, and only if the first link equals
  `reverse()`'s.
- Everything else calls `reverse()`. An overridden or already patched `url_for_result()` is left alone.
- It has its own switch, `ROW_LINKS`, on by default.

## Consequences
- As of 2026-12-19, on top of #2: 1.11x on a 100-row list, 1.07x on the user list, 1.00x to 1.03x on
  an editable list. Other pages don't change.
- A link with a text key, which falls back, measured 1.00x, so there is no slower case to sign off.
- Models with UUID or text keys gain nothing.

## Alternatives considered
- A faster `reverse()`, and the admin's `add_preserved_filters()`: see
  [0011](0011-speedups-not-built.md).
- Checking only that the first link equals `reverse()`'s: not enough. A custom converter or a narrow
  regex can agree on one key and differ on the next.
