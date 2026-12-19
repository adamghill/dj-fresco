"""System checks: everything that leaves a fast path off is reported."""

from unittest import mock

import django
import pytest
from django.test.utils import override_settings
from test_selfcheck import TEXT, _broken_input, _fresh_self_test  # noqa: F401 - autouse fixture

import dj_fresco
from dj_fresco import checks, widgets


def _ids(messages):
    return [m.id for m in messages]


def test_clean_configuration_reports_nothing():
    assert checks.check() == []


def test_check_reports_untested_django():
    dj_fresco.uninstall()
    with mock.patch.object(django, "VERSION", (9, 9, 0, "final", 0)):
        dj_fresco.install()
        messages = checks.check()
    assert _ids(messages) == ["dj_fresco.W001"]
    assert "9.9" in messages[0].hint


def test_check_reports_self_test_failure():
    with mock.patch.dict(widgets._RAW, {TEXT: _broken_input}):
        dj_fresco.run_self_test()
    messages = checks.check()
    assert _ids(messages) == ["dj_fresco.W002"]
    assert "WIDGETS" in messages[0].msg


def test_check_reports_widgets_switched_off():
    with (
        mock.patch.object(widgets, "_ON", False),
        mock.patch.object(widgets, "disabled_reason", "why"),
    ):
        messages = checks.check()
    assert _ids(messages) == ["dj_fresco.W003"]
    assert messages[0].hint == "why"


@pytest.mark.parametrize(
    ("options", "hint"),
    [
        (
            {
                "loaders": [
                    "django.template.loaders.filesystem.Loader",
                    "django.template.loaders.app_directories.Loader",
                    "django.template.loaders.filesystem.Loader",
                ]
            },
            "cached.Loader",
        ),
        ({"string_if_invalid": "?"}, "string_if_invalid"),
    ],
)
def test_check_reports_configuration_without_speedup(options, hint):
    templates = [
        {
            "BACKEND": "django.template.backends.django.DjangoTemplates",
            "DIRS": [str(widgets._FORMS_TEMPLATES)],
            "OPTIONS": options,
        }
    ]
    with override_settings(
        TEMPLATES=templates, FORM_RENDERER="django.forms.renderers.TemplatesSetting"
    ):
        messages = checks.check()
    assert _ids(messages) == ["dj_fresco.W004"]
    assert hint in messages[0].hint


def test_check_silent_when_switched_off_in_settings():
    with override_settings(DJ_FRESCO={"ENABLED": False}):
        assert checks.check() == []
