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
- Digits are grouped by slicing, not one at a time, and follow stock's rules for uneven groups such as
  `(3, 2, 0)`. An unusual grouping or separator type goes to stock. (Until 2026-12-20 all grouping
  did.)
- Caches are bounded and hold format strings and separators, never request data.

## Consequences
- `dateformat.format(dt, "Y-m-d H:i")` went from 6.29 to 0.63 µs.
- The number gain is small: about 1.2x to 1.3x per call, and 17.1 to 17.0 ms on a 100-row
  changelist.
- `_format_cache` is private and Django rebinds it, so it is read through the module on each call.

## Grouped numbers
Grouped numbers used to pay for the checks and then fall back, at 0.95x to 0.97x of stock. Measured on
2026-12-20 with `USE_THOUSAND_SEPARATOR` on (Django 6.1.4, Python 3.14.2, best of 15 rounds):

| call | stock | dj-fresco |
|---|---:|---:|
| `localize(1234567)` | 1992 ns | 1459 ns (1.37x) |
| `localize(1234567.5)` | 2494 ns | 1753 ns (1.42x) |
| `localize(123)` | 1689 ns | 1175 ns (1.44x) |
| `number_format(Decimal("1234567.89"), 2)` | 2915 ns | 2078 ns (1.40x) |
