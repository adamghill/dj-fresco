# 0012. Truncate ASCII text with a slice

Status: Accepted · 2026-12-19 · [#3](https://github.com/adamghill/dj-fresco/pull/3)

## Context
`truncatechars` was one of the slower built-in filters that a small Python change could fix.
Django looks at each character in turn, because combining characters don't count towards the
length. ASCII text has none.

## Decision
- For ASCII text, `Truncator._text_chars()` uses `len()` and a slice. All other text goes to stock.
- Django's own functions still work out the suffix, and are called even when nothing is cut, so a
  translated, custom or broken suffix behaves as in stock.
- It has its own switch, `TEXT`, on by default.

## Consequences
- As of 2026-12-19, `Truncator.chars()` is 1.1x to 5.5x faster on ASCII text, and a 50-row template
  using `truncatechars` is 1.4x to 1.9x faster.
- Text that falls back measured 0.98x to 1.00x of stock, up to about 0.1 µs a call. The
  maintainer accepted this on 2026-12-20. Its benchmark case is `Truncator.chars(80), accented text`.
- It helps only projects on Django's engine, or code that calls `Truncator` itself:
  jefftriplett/django-rusty-templates-agentic has its own `truncatechars`
  ([0001](0001-leave-the-template-engine-alone.md)).

## Alternatives considered
- Rust for the slowest filters (`striptags`, `truncatewords_html`, `truncatechars_html`): most of
  `striptags` is Python's `HTMLParser`, whose handling of broken HTML would have to be matched on
  every Python version. It would also need compiled wheels ([0008](0008-no-rust.md)).
