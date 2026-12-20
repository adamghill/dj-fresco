# 0010. Plain strings skip the lazy-string check when escaping

Status: Prototype · 2026-12-18 · [#2](https://github.com/adamghill/dj-fresco/pull/2) (open), branch [`escaping-fast-path`](https://github.com/adamghill/dj-fresco/tree/escaping-fast-path)

## Context
Django wraps `escape()` and `mark_safe()` in `keep_lazy`, which looks through the arguments for
a lazy string on every call. For a plain string that takes longer than the escaping.
`{{ variables }}`, `format_html()` and the admin's list cells all go through these functions,
thousands of times on a 100-row changelist.

These functions also protect every template from script injection, so a mistake here matters more
than in any other feature.

## Decision
- `escape()`, `conditional_escape()` and `mark_safe()` test for exactly `str` or `SafeString`
  first and skip the wrapper. Every other type goes to stock ([0002](0002-identical-or-stock.md)).
- The escaping is still Python's `html.escape()`. Only the dispatch around it changes.
- `conditional_escape()` looks `escape` up in `django.utils.html` on each call, as stock does, so a
  project that replaces `escape` still gets its own.
- The replacements are put into every Django module already loaded, not a fixed list, because
  so many import these functions by name.
- It is its own feature, `ESCAPING`, on by default, with self-test cases
  ([0005](0005-switch-off-when-django-changes.md)).

## Consequences
- On top of the other features, admin pages are 1.02x to 1.16x faster. The 100-row author
  changelist went from 8.52 to 7.33 ms.
- It speeds up every template, not only forms. It still changes functions the engine calls,
  not the engine ([0001](0001-leave-the-template-engine-alone.md)).
- Project code that imported `escape` before dj-fresco was installed keeps stock's.
- The three functions join the list to re-audit for each Django release.

## Open: types that fall back are slower than stock
Each pays about 30 to 70 ns for the check. Measured on 2026-12-19 on the PR branch (`1f37a0f`,
Django 6.1.4, Python 3.14.2, best of 15 rounds):

| call | stock | dj-fresco |
|---|---:|---:|
| `escape(str)` | 644 ns | 287 ns (2.24x) |
| `conditional_escape(str)` | 700 ns | 330 ns (2.12x) |
| `mark_safe(str)` | 479 ns | 115 ns (4.15x) |
| `conditional_escape(lazy string)` | 795 ns | 464 ns (1.71x) |
| `escape(lazy string)` | 459 ns | 492 ns (0.93x) |
| `mark_safe(lazy string)` | 438 ns | 480 ns (0.91x) |
| `conditional_escape(int)` | 697 ns | 766 ns (0.91x) |
| `conditional_escape(object with __html__)` | 123 ns | 157 ns (0.78x) |

No measured page is slower. The shared conventions still need a person's sign-off and a benchmark
case allowed by name for any measured case that loses to stock, and the PR has neither yet.

## Alternatives considered
- Replacing `format_html()` too: it calls these functions itself, and replacing it saved only
  about 100 ns a call more.
