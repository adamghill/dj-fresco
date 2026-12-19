"""dj-fresco switches on only under the Django versions it was tested with."""

from unittest import mock

import django
from django import forms
from django.test.utils import override_settings
from helpers import count_template_renders

import dj_fresco

UNTESTED = (9, 9, 0, "final", 0)


def _textinput():
    return forms.TextInput(attrs={"class": "c"}).render("n", "v")


def test_untested_django_installs_nothing():
    dj_fresco.uninstall()
    with mock.patch.object(django, "VERSION", UNTESTED):
        dj_fresco.install()
        assert not dj_fresco.is_installed()
        assert "9.9" in dj_fresco.stats()["disabled_reason"]
        with count_template_renders() as renders:
            _textinput()
        assert renders


def test_untested_django_can_be_allowed():
    dj_fresco.uninstall()
    with mock.patch.object(django, "VERSION", UNTESTED):
        dj_fresco.install(allow_untested_django=True)
        assert dj_fresco.is_installed()
        assert dj_fresco.stats()["disabled_reason"] is None


def test_untested_django_allowed_from_settings():
    dj_fresco.uninstall()
    with mock.patch.object(django, "VERSION", UNTESTED):
        with override_settings(DJ_FRESCO={"ALLOW_UNTESTED_DJANGO": True}):
            assert dj_fresco.is_installed()
        assert not dj_fresco.is_installed()  # settings restored: gated again


def test_tested_versions_include_this_one():
    assert django.VERSION[:2] in dj_fresco.conf.TESTED_DJANGO
