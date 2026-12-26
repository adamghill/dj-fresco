# Changelog

## Unreleased

## 0.1.0

First release: faster rendering for Django's forms, admin and templates, with output
byte-identical to stock Django.

- Add fast paths for form widgets, form layouts and labels, dates, numbers, escaping,
  `truncatechars` and the admin's row links. Each has its own switch in `DJ_FRESCO`.
- Add a startup self-test that switches off any fast path whose output differs from stock, and
  system checks that report what is off.
- Add support for Python 3.11 to 3.15 and Django 5.2, 6.0 and 6.1.
