# 0006. Dates and numbers reuse Django's own parsing, methods and caches

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
`dateformat` splits the format string with a regex on every call, then makes a method call per
character. `number_format` makes three `get_format()` calls per number. Both depend on the
active language, and dates also on time zones, which are easy to copy wrongly.

## Decision
- A date format string is compiled once into a single `%`-format over the value's fields. It is
  split with Django's own regexes, and names (months, days, `P`) come from Django's own methods,
  so translations are untouched.
- Timezone characters (`e I O T Z r`) always go to stock.
- Number separators are read from Django's `_format_cache`, not from a second cache. If an entry
  is missing, stock runs and fills it.
- Numbers with grouping go to stock.
- Caches are bounded and hold format strings and separators, never request data.

## Consequences
- `dateformat.format(dt, "Y-m-d H:i")` went from 6.29 to 0.63 µs.
- The number gain is small: about 1.2x to 1.3x per call, and 17.1 to 17.0 ms on a 100-row
  changelist.
- `_format_cache` is private and Django rebinds it, so it is read through the module on each call.

## Open: grouped numbers are slower than stock
With `USE_THOUSAND_SEPARATOR` on, a grouped number pays for the check and then falls back.
Measured on 2026-12-19 (Django 6.1.4, Python 3.14.2, best of 15 rounds):

| call | stock | dj-fresco |
|---|---:|---:|
| `localize(1234567)` | 1960 ns | 2058 ns (0.95x) |
| `number_format(Decimal("1234567.89"), 2)` | 2964 ns | 3069 ns (0.97x) |

The shared conventions allow a case slower than stock only with a person's sign-off, an ADR and a
benchmark case allowed by name. This one has no recorded sign-off and no benchmark case. The choices are
to accept it that way, add a grouping fast path, or drop `NUMBERS`.
