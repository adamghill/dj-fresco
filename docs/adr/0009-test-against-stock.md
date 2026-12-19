# 0009. Tests compare with stock, check the fast path ran, and are mutation-checked

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
The promise is "the same as stock" ([0002](0002-identical-or-stock.md)), and an expected string
written by hand only says what its author believed stock does. Correct output can also come from a
silent fallback. And the first drafts of several guard tests passed with the bug still in place,
because another guard caught the case.

## Decision
- Every test runs the same call with dj-fresco on and off, and compares value, type and
  exception. Hypothesis does the same with random input.
- Every fast path has a test with a spy that it actually ran.
- Every guard has a mutation in `ci/mutation_check.py` that puts the bug back. All must be caught.
- Django's own suite runs with dj-fresco installed, and may fail only where stock does.

## Consequences
- Differential tests found behaviour nobody had predicted: formatting a lazy `SafeString` with
  `"%s"` gives back a `SafeString`, which stock leaves unescaped.
- Adding a guard means adding a test and a mutation, and a refactor can require updating the
  text a mutation matches.
