# 0004. Patch Django in place, with a switch per feature and an exact uninstall

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
The speedup has to reach widgets, templates and the admin without projects changing code.
Django also imports many helpers by name, so patching only the module that defines a function
misses those callers.

## Decision
- Adding the app is the only setup. `install()` replaces attributes on Django's modules and
  classes. Classes are never swapped, so `isinstance` and class identity don't change.
- Functions are also replaced in the Django modules that imported them by name.
- `DJ_FRESCO` has `ENABLED` and a switch per feature. Each replacement checks its own switch
  and behaves as stock when it is off.
- `uninstall()` restores every attribute exactly, then fixes names that modules imported later
  picked up from a patched module.
- `stats()` reports what is patched, what is off and why, and cache sizes. There are no hit
  counters: counting every call costs more than it tells you.

## Consequences
- The tests can switch between stock and fast in one process, which is what makes comparing
  them practical ([0009](0009-test-against-stock.md)).
- Project code that imported a patched function by name before `install()` keeps stock's
  version. It is correct, only slower.
- Monkeypatching Django's internals after `install()` isn't noticed, apart from the few places
  checked on each call. The README lists these limits.
