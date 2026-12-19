# 0008. No Rust extension

Status: Rejected · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
dj-mint uses Rust because building model rows is a lot of computation per row. The question was
whether dj-fresco should do the same.

## Decision
Stay pure Python. What is left after the Python fast paths is mostly dispatch:
- A compiled date format takes about 0.3 µs per date.
- A widget's string takes about 1 µs, mostly the checks and Django's own `get_context()`.
- The rest of a date's cost is the template engine and two `asgiref.Local` lookups.
  `get_language()` alone takes about 1 µs when no translation is active.

Rust would shrink none of these.

## Consequences
- One pure-Python wheel, with no build step or per-platform release.
- Look at this again only if a profile shows real computation, not calls into Django.
