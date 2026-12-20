# 0010. Plain strings skip the lazy-string check when escaping

Status: Prototype · 2026-12-18, reworked 2026-12-20 · [#2](https://github.com/adamghill/dj-fresco/pull/2) (open), branch [`escaping-fast-path`](https://github.com/adamghill/dj-fresco/tree/escaping-fast-path)

## Context
Django wraps `escape()` and `mark_safe()` in `keep_lazy`, which looks through the arguments for
a lazy string on every call. For a plain string that takes longer than the escaping.
`{{ variables }}`, `format_html()` and the admin's list cells all go through these functions,
thousands of times on a 100-row changelist.

These functions also protect every template from script injection, so a mistake here matters more
than in any other feature.

## Decision
- `escape()`, `conditional_escape()` and `mark_safe()` test for exactly `str` or `SafeString`
  first and skip the wrapper.
- Every other type is finished in the replacement too. Calling stock after the checks made those
  types slower than stock alone. `escape()` and `mark_safe()` call Django's own function from inside
  the `keep_lazy` wrapper, so it isn't copied. `conditional_escape()` has no wrapper, so its
  few lines are copied; they are the same in Django 5.2, 6.0 and 6.1.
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

## Open: one case is slower than stock
Measured on 2026-12-20 (Django 6.1.4, Python 3.14.2, best of 15 rounds):

| call | stock | dj-fresco |
|---|---:|---:|
| `escape(str)` | 675 ns | 296 ns (2.28x) |
| `escape(lazy string)` | 491 ns | 205 ns (2.40x) |
| `escape(int)` | 668 ns | 344 ns (1.94x) |
| `conditional_escape(str)` | 725 ns | 339 ns (2.14x) |
| `conditional_escape(lazy string)` | 815 ns | 480 ns (1.70x) |
| `conditional_escape(int)` | 724 ns | 430 ns (1.68x) |
| `conditional_escape(object with __html__)` | 128 ns | 152 ns (0.84x) |
| `mark_safe(str)` | 529 ns | 141 ns (3.75x) |
| `mark_safe(lazy string)` | 480 ns | 204 ns (2.35x) |

Objects with `__html__` are mostly forms and form fields, which take far longer to render than the
24 ns lost. The shared conventions still need a person's sign-off for it. Its benchmark case is
`conditional_escape(__html__ object)`.

## Alternatives considered
- Replacing `format_html()` too: it calls these functions itself, and replacing it saved only
  about 100 ns a call more.
- Testing for `__html__` before `SafeString`, to remove the slow case: it made `SafeString`, which is
  far more common, slower than stock instead.
