"""dj-fresco: byte-identical fast paths for Django's UI layer.

Add "dj_fresco" to INSTALLED_APPS; `install()` runs from AppConfig.ready().
Everything is patched in place and `uninstall()` restores it exactly.
"""

import sys

from . import conf
from .patching import Patches

__all__ = ["install", "is_installed", "stats", "uninstall"]

_patches = Patches()
_features = frozenset()
_modules_at_install = frozenset()
# Why install() patched nothing (an untested Django version), or None.
disabled_reason: str | None = None


def install(
    features=None,
    *,
    ignore_test_instrumentation=None,
    allow_untested_django=None,
    _from_settings=False,
):
    """Patch Django in place. Idempotent.

    features: iterable of "WIDGETS", "DATES", "NUMBERS", "ESCAPING",
    "TEXT", "ROW_LINKS"; default: what settings.DJ_FRESCO enables (pass it explicitly to install before
    settings are configured, e.g. from a settings module).

    ignore_test_instrumentation: render widgets on the fast path even while
    the test runner instruments Template._render. assertTemplateUsed() then
    stops seeing widget templates; only for running a test suite *through*
    the fast path. Default: settings.DJ_FRESCO["IGNORE_TEST_INSTRUMENTATION"].

    allow_untested_django: patch even when django.VERSION is not one of
    conf.TESTED_DJANGO. Default: settings.DJ_FRESCO["ALLOW_UNTESTED_DJANGO"]
    (False when settings aren't configured yet).

    Once the app registry is ready, a self-test compares each feature with
    stock and switches off any that differ (see selfcheck.py).
    """
    global _features, _modules_at_install, disabled_reason
    with _patches.lock:
        # ROW_LINKS alone may have nothing to patch yet (see _install_row_links).
        if _patches or _features:
            return
        _connect_signals()
        _modules_at_install = frozenset(sys.modules)
        if features is None or _from_settings:
            features = conf.enabled_features()
        if ignore_test_instrumentation is None:
            ignore_test_instrumentation = conf.options()["IGNORE_TEST_INSTRUMENTATION"]
        from . import widgets

        widgets.IGNORE_TEST_INSTRUMENTATION = bool(ignore_test_instrumentation)
        features = frozenset(features)
        unknown = features - set(conf.FEATURES)
        if unknown:
            raise ValueError(f"unknown dj_fresco features: {sorted(unknown)}")
        if allow_untested_django is None:
            from django.conf import settings

            allow_untested_django = settings.configured and conf.options()["ALLOW_UNTESTED_DJANGO"]
        disabled_reason = _untested_django()
        if disabled_reason is not None and not allow_untested_django:
            return
        disabled_reason = None
        if "WIDGETS" in features:
            _install_widgets()
        if "DATES" in features:
            _install_dates()
        if "NUMBERS" in features:
            _install_numbers()
        if "ESCAPING" in features:
            _install_escaping()
        if "TEXT" in features:
            _install_text()
        _features = features
        _install_row_links()
        conf.bump_generation()
        from django.apps import apps

        if apps.apps_ready:
            ensure_self_test()


def run_self_test():
    """Compare every installed feature with stock and switch off any that differ.
    install() runs it when the app registry is ready, AppConfig.ready() otherwise.
    Call it yourself after install() from a settings module without the app in
    INSTALLED_APPS. Returns {feature: None or the first difference}."""
    from . import selfcheck

    with _patches.lock:
        _install_row_links(late=True)
        return selfcheck.run(_features)


def ensure_self_test():
    """Run the self-test for installed features not yet tested in this process;
    re-apply what earlier runs found."""
    from . import selfcheck

    with _patches.lock:
        _install_row_links(late=True)
        selfcheck.reapply()
        untested = _features - selfcheck.results.keys()
        if untested:
            selfcheck.run(untested)


def _untested_django():
    import django

    if django.VERSION[:2] in conf.TESTED_DJANGO:
        return None
    tested = ", ".join(f"{a}.{b}" for a, b in conf.TESTED_DJANGO)
    return (
        f"Django {django.get_version()} is not a version this dj-fresco release was tested with "
        f"({tested}); set DJ_FRESCO['ALLOW_UNTESTED_DJANGO'] = True to enable it anyway"
    )


def uninstall():
    global _features
    with _patches.lock:
        from . import dates, escaping, numbers, row_links, text, widgets

        widgets.disable()
        dates._ON = False
        numbers._ON = False
        escaping._ON = False
        text._ON = False
        _patches.restore()
        _sweep()
        dates.clear()
        numbers.clear()
        row_links.uninstall()
        _features = frozenset()
        conf.bump_generation()


def _connect_signals():
    """Receivers live for the process (connected once, by dispatch_uid): they
    must also work when install() is called without the app in INSTALLED_APPS."""
    from django.core.signals import setting_changed
    from django.utils.autoreload import file_changed

    setting_changed.connect(_setting_changed, dispatch_uid="dj_fresco.setting_changed")
    # A template file edited under runserver can change which file a widget
    # template name resolves to (Django resets its loaders on the same signal).
    file_changed.connect(conf.bump_generation, dispatch_uid="dj_fresco.file_changed")


def _setting_changed(*, setting, **kwargs):
    conf.bump_generation()
    if setting == "DJ_FRESCO":
        # Settings win over whatever install() was last called with.
        uninstall()
        install(_from_settings=True)


def _sweep():
    """Rebind names that modules imported *after* install() picked up from a
    patched module (`from django.utils.formats import number_format` in a
    templatetags module loaded lazily). Those replacements would behave as stock
    anyway (each checks its _ON flag), but uninstall() should leave no trace."""
    from . import dates, escaping, numbers, widgets

    stock_for = {
        id(widgets.render): widgets._STOCK_WIDGET_RENDER,
        id(widgets.renderable_render): widgets._STOCK_RENDERABLE_RENDER,
        id(dates.format): dates.STOCK_FORMAT,
        id(dates.time_format): dates.STOCK_TIME_FORMAT,
        id(numbers.number_format): numbers.STOCK_NUMBER_FORMAT,
        id(numbers.format): numbers.STOCK_NF_FORMAT,
        **{id(new): stock for stock, new in escaping.REPLACEMENTS},
    }
    # Modules present at install() time were handled by the patch records.
    for name in sys.modules.keys() - _modules_at_install:
        module = sys.modules.get(name)
        if name.startswith("dj_fresco") or not hasattr(module, "__dict__"):
            continue
        d = module.__dict__
        for attr, value in list(d.items()):
            stock = stock_for.get(id(value))
            if stock is not None:
                d[attr] = stock


def is_installed():
    return bool(_patches)


def stats():
    """What is patched and how big the caches are. There are deliberately no
    hit counters: a counter on every call costs more than it tells you."""
    from . import dates, numbers, selfcheck, widgets

    return {
        "installed": bool(_patches),
        "disabled_reason": disabled_reason,
        "features": sorted(_features),
        "self_test": {f: v for f, v in selfcheck.results.items() if f in _features},
        "patched": _patches.describe(),
        "widget_templates": sorted(widgets.TEMPLATES) if widgets._ON else [],
        "widgets_disabled_reason": widgets.disabled_reason,
        "date_plans": dates.cache_size(),
        "number_formats": numbers.cache_size(),
    }


def _install_widgets():
    from django.forms import utils as forms_utils
    from django.forms import widgets as widgets_mod

    from . import widgets

    if widgets.enable():
        _patches.set(widgets_mod.Widget, "render", widgets.render)
        # __str__ and __html__ are bound to the same function object at class
        # creation (`__str__ = render`): str(error_list) never looks up .render.
        mixin = forms_utils.RenderableMixin
        for attr in ("render", "__str__", "__html__"):
            if mixin.__dict__.get(attr) is widgets._STOCK_RENDERABLE_RENDER:
                _patches.set(mixin, attr, widgets.renderable_render)


def _install_dates():
    from django.template import defaultfilters
    from django.utils import dateformat

    from . import dates

    owners = [dateformat, defaultfilters]
    _patches.replace_everywhere(dates.STOCK_FORMAT, dates.format, owners)
    _patches.replace_everywhere(dates.STOCK_TIME_FORMAT, dates.time_format, owners)
    dates._ON = True


def _install_numbers():
    from . import numbers

    numbers.install(_patches)


def _install_escaping():
    from . import escaping

    escaping.install(_patches)


def _install_text():
    from . import text

    text.install(_patches)


def _install_row_links(*, late=False):
    """The admin can't be imported until models are loaded, so an install() from a settings
    module leaves this to the calls that follow: ensure_self_test() and run_self_test()."""
    from . import row_links, selfcheck

    if "ROW_LINKS" in _features and not row_links.is_patched():
        row_links.install(_patches)
        if late and row_links.is_patched() and selfcheck.results.get("ROW_LINKS", "") is None:
            del selfcheck.results["ROW_LINKS"]  # recorded while it was off: test it now
