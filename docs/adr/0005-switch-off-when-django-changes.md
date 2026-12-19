# 0005. Switch off when Django isn't the one this was written against

Status: Accepted · 2026-12-18 · [`e42e7e4`](https://github.com/adamghill/dj-fresco/commit/e42e7e4)

## Context
The fast paths are copies of what Django's templates and a few functions do. A Django release,
or a security fix in a patch release, can change the original and leave the copy silently wrong.

## Decision
Three checks, each covering what the others miss:
- **Version.** Nothing is patched on a Django minor version outside `conf.TESTED_DJANGO`, unless
  `ALLOW_UNTESTED_DJANGO` is set. Patch releases are allowed.
- **Template source.** Each bundled template is compared at install with the source it was
  written against. A difference switches off only the fast paths that include it.
- **Self-test.** At startup each feature renders a fixed set of cases both ways. A feature that
  differs is off for the life of the process.

`manage.py check` reports anything that is off (W001 to W004).

## Consequences
- A new Django minor version gets no speedup until a dj-fresco release adds it.
- Startup takes about 15 ms longer, once per process.
- The self-test proves only its own cases. A change that affects unusual inputs can still get
  through, so each release is also audited by hand (the list is in `AGENTS.md`).
- Every new fast path needs self-test cases.
