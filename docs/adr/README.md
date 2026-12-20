# Architecture decision records

An ADR records a choice between alternatives, or an idea that was rejected or deferred. Bug
fixes live in commit messages and PR descriptions; the rules they left behind live in
`AGENTS.md` (Invariants) with the tests that guard them.

Statuses: **Accepted** (on `main`), **Prototype** (branch / open PR), **Experimental**
(opt-in, being tested), **Proposed**, **Deferred**, **Rejected**.

The Status line links the commits, PRs and branches that carry the decision, e.g.
[`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4) ([#1](https://github.com/adamghill/dj-fresco/pull/1)).
Link only what is pushed: a commit that was rebased gets its new hash.
A mention of another ADR links to its file, e.g. [0002](0002-identical-or-stock.md).

ADRs 0001 to 0009 were written on 2026-12-19, after the code, from the README, `AGENTS.md`, the
docstrings and the PRs.

| # | Decision | Status |
|---|---|---|
| 0001 | [Speed up what Django renders itself; leave the template engine alone](0001-leave-the-template-engine-alone.md) | Accepted |
| 0002 | [Output is byte-identical, or stock renders it](0002-identical-or-stock.md) | Accepted |
| 0003 | [Replace only a widget's template rendering, and only for Django's exact template source](0003-replace-only-the-template-rendering.md) | Accepted |
| 0004 | [Patch Django in place, with a switch per feature and an exact uninstall](0004-patch-in-place-with-switches.md) | Accepted |
| 0005 | [Switch off when Django isn't the one this was written against](0005-switch-off-when-django-changes.md) | Accepted |
| 0006 | [Dates and numbers reuse Django's own parsing, methods and caches](0006-dates-and-numbers-reuse-django.md) | Accepted |
| 0007 | [Widgets go back to templates while the test runner is watching](0007-respect-test-instrumentation.md) | Accepted |
| 0008 | [No Rust extension](0008-no-rust.md) | Rejected |
| 0009 | [Tests compare with stock, check the fast path ran, and are mutation-checked](0009-test-against-stock.md) | Accepted |
| 0010 | [Plain strings skip the lazy-string check when escaping](0010-escaping-skips-the-lazy-check.md) | Prototype ([#2](https://github.com/adamghill/dj-fresco/pull/2)) |
| 0011 | [Speedups measured and not built](0011-speedups-not-built.md) | Rejected |
| 0012 | [Truncate ASCII text with a slice](0012-truncate-ascii-with-a-slice.md) | Prototype ([#3](https://github.com/adamghill/dj-fresco/pull/3)) |
| 0013 | [Build admin row links from the first one](0013-build-admin-row-links-from-the-first.md) | Prototype ([#5](https://github.com/adamghill/dj-fresco/pull/5)) |
