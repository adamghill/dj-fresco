"""install()/uninstall() patch in place and restore exactly; the runtime switches."""

from django.forms import widgets as widgets_mod
from django.template import base as template_base
from django.template import defaultfilters
from django.test.utils import override_settings
from django.utils import dateformat, formats, html, numberformat, safestring

import dj_fresco
from dj_fresco import dates, escaping, numbers, widgets

REPLACEMENTS = {
    widgets.render,
    dates.format,
    dates.time_format,
    numbers.number_format,
    numbers.format,
    escaping.escape,
    escaping.conditional_escape,
    escaping.mark_safe,
}

PATCH_POINTS = [
    (widgets_mod.Widget, "render"),
    (dateformat, "format"),
    (dateformat, "time_format"),
    (defaultfilters, "format"),
    (defaultfilters, "time_format"),
    (formats, "number_format"),
    (numberformat, "format"),
    (template_base, "localize"),
    (template_base, "conditional_escape"),
    (html, "escape"),
    (html, "conditional_escape"),
    (html, "mark_safe"),
    (safestring, "mark_safe"),
]


def snapshot():
    return {(o, n): o.__dict__.get(n) for o, n in PATCH_POINTS}


def test_uninstall_restores_every_patched_attribute():
    dj_fresco.uninstall()
    before = snapshot()
    assert before[widgets_mod.Widget, "render"] is widgets._STOCK_WIDGET_RENDER
    assert before[dateformat, "format"] is dates.STOCK_FORMAT
    assert before[formats, "number_format"] is numbers.STOCK_NUMBER_FORMAT
    dj_fresco.install()
    during = snapshot()
    assert during[widgets_mod.Widget, "render"] is widgets.render
    assert during[dateformat, "format"] is dates.format
    assert during[defaultfilters, "format"] is dates.format
    assert during[formats, "number_format"] is numbers.number_format
    assert during[numberformat, "format"] is numbers.format
    assert during[html, "escape"] is escaping.escape
    assert during[template_base, "conditional_escape"] is escaping.conditional_escape
    assert during[safestring, "mark_safe"] is escaping.mark_safe
    dj_fresco.uninstall()
    assert snapshot() == before
    assert not dj_fresco.is_installed()


def test_install_is_idempotent():
    dj_fresco.install()
    n = len(dj_fresco.stats()["patched"])
    dj_fresco.install()
    assert len(dj_fresco.stats()["patched"]) == n


def test_enabled_false_is_a_no_op():
    before_render = widgets_mod.Widget.__dict__["render"]
    assert before_render is widgets.render
    with override_settings(DJ_FRESCO={"ENABLED": False}):
        assert not dj_fresco.is_installed()
        assert widgets_mod.Widget.__dict__["render"] is widgets._STOCK_WIDGET_RENDER
        assert dateformat.format is dates.STOCK_FORMAT
    assert dj_fresco.is_installed()
    assert widgets_mod.Widget.__dict__["render"] is widgets.render


def test_per_feature_switches():
    off = dict.fromkeys(["WIDGETS", "NUMBERS", "ESCAPING", "TEXT", "ROW_LINKS"], False)
    with override_settings(DJ_FRESCO=off):
        assert dj_fresco.stats()["features"] == ["DATES"]
        assert widgets_mod.Widget.__dict__["render"] is widgets._STOCK_WIDGET_RENDER
        assert dateformat.format is dates.format
        assert formats.number_format is numbers.STOCK_NUMBER_FORMAT
        assert html.escape is escaping.STOCK_ESCAPE
    assert dj_fresco.stats()["features"] == [
        "DATES",
        "ESCAPING",
        "NUMBERS",
        "ROW_LINKS",
        "TEXT",
        "WIDGETS",
    ]


def test_replacements_left_behind_behave_as_stock():
    """A module that imported a replacement by name while installed keeps it after
    uninstall(); it must then just call stock."""
    import datetime as dt
    from decimal import Decimal

    fast_format, fast_nf = dates.format, numbers.number_format
    dj_fresco.uninstall()
    from helpers import count_stock_dateformat

    with count_stock_dateformat() as calls:
        fast_format(dt.datetime(2026, 1, 1), "Y")
    assert calls
    assert fast_nf(Decimal("1.5"), 2) == numbers.STOCK_NUMBER_FORMAT(Decimal("1.5"), 2)


def test_stats_shape():
    s = dj_fresco.stats()
    assert s["installed"] is True
    assert "django/forms/widgets/checkbox.html" in s["widget_templates"]
    assert s["widgets_disabled_reason"] is None


def test_no_django_module_keeps_a_replacement_after_uninstall():
    import sys

    def leftovers():
        return [
            (name, attr)
            for name, m in list(sys.modules.items())
            if name.startswith("django") and hasattr(m, "__dict__")
            for attr, v in list(vars(m).items())
            if any(v is r for r in REPLACEMENTS)
        ]

    assert leftovers()  # sanity: installed
    dj_fresco.uninstall()
    assert leftovers() == []
    assert "render" not in vars(widgets_mod.Input)  # inherited again, not copied down


def test_uninstall_rebinds_names_imported_while_installed():
    import importlib
    import sys

    sys.modules.pop("testapp.late_import", None)
    dj_fresco.uninstall()
    dj_fresco.install()
    late = importlib.import_module("testapp.late_import")
    assert late.number_format is numbers.number_format
    assert late.format is dates.format
    dj_fresco.uninstall()
    assert late.number_format is numbers.STOCK_NUMBER_FORMAT
    assert late.format is dates.STOCK_FORMAT
    assert late.time_format is dates.STOCK_TIME_FORMAT
