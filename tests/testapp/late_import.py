"""Imported by tests/unit/test_install.py only after install(): binds the
patched names by value, like a lazily loaded templatetags module would."""

from django.utils.dateformat import format, time_format  # noqa: A004, F401
from django.utils.formats import number_format  # noqa: F401
