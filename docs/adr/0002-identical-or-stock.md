# 0002. Output is byte-identical, or stock renders it

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
dj-fresco changes how every form, date and number in a project is rendered, after adding one
line to `INSTALLED_APPS`. Nobody will review each page for differences.

## Decision
- The output matches stock Django's: the same HTML, the same type (`SafeString` or `str`) and
  the same exceptions.
- Any input the fast path can't prove identical goes to stock. A wrong guess is a correctness
  bug, not a performance bug.
- Values are accepted by exact type (`type(x) is str`), never `isinstance`. A subclass can
  override `__str__` or any field.

## Consequences
- Some ordinary inputs stay at stock speed: `str` subclasses, numbers as labels (the template
  localises them), callables, and date formats with a timezone character. The README lists
  them all.
- A case that falls back pays for the check first, so checks have to be cheap.
- Each new fast path needs a list of what it refuses, and a test for each refusal
  ([0009](0009-test-against-stock.md)).

## Alternatives considered
- Accepting subclasses through `isinstance`: it covers more values, but is wrong for any
  subclass that overrides what gets printed.
