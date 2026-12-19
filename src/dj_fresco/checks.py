"""System checks (`manage.py check`, and on runserver/migrate): say which fast
paths are off and why, so a silent fallback to stock speed is visible.

Every message is a Warning: the site still renders correctly, at stock speed.
Silence one with SILENCED_SYSTEM_CHECKS = ["dj_fresco.W00n"].
"""

from django.core import checks


def register():
    checks.register(check, "dj_fresco")


def check(app_configs=None, **kwargs):
    import dj_fresco

    from . import conf, selfcheck, widgets

    if not conf.options()["ENABLED"]:
        return []
    out = []
    if dj_fresco.disabled_reason is not None:
        out.append(
            checks.Warning(
                "dj-fresco is switched off: this Django version is untested.",
                hint=dj_fresco.disabled_reason,
                id="dj_fresco.W001",
            )
        )
        return out
    for feature, failure in sorted(selfcheck.results.items()):
        if failure is not None:
            out.append(
                checks.Warning(
                    f"dj-fresco {feature} is switched off: its startup self-test differed from stock Django.",
                    hint=f"{failure}. Please report this with your Django version.",
                    id="dj_fresco.W002",
                )
            )
    installed = dj_fresco.stats()["features"]
    if "WIDGETS" in installed and selfcheck.results.get("WIDGETS") is None:
        if not widgets._ON:
            out.append(
                checks.Warning(
                    "dj-fresco WIDGETS is switched off.",
                    hint=widgets.disabled_reason,
                    id="dj_fresco.W003",
                )
            )
        else:
            reason = _default_renderer_problem()
            if reason is not None:
                out.append(
                    checks.Warning(
                        "Form widgets render through stock Django templates (no speedup) with this configuration.",
                        hint=reason,
                        id="dj_fresco.W004",
                    )
                )
    return out


def _default_renderer_problem():
    """Why the fast path won't serve the default form renderer, or None."""
    from django.forms.renderers import get_default_renderer

    from . import widgets

    try:
        renderer = get_default_renderer()
        if widgets.verify(renderer, widgets.INPUT):
            return None
        engine = renderer.get_template(widgets.INPUT).template.engine
    except Exception as e:  # noqa: BLE001 - a check must not crash the command
        return f"The default form renderer could not be checked ({type(e).__name__}: {e})."
    if not widgets._renderer_ok(renderer):
        return "FORM_RENDERER, Template._render or the renderer's methods are customised."
    if engine.autoescape is not True or engine.string_if_invalid != "":
        return "The template engine sets autoescape=False or a string_if_invalid."
    if any(type(loader) not in widgets._STABLE_LOADERS for loader in engine.template_loaders):
        return (
            "A template loader other than django.template.loaders.cached.Loader (or locmem) is "
            "configured. Wrap your loaders in the cached loader."
        )
    return (
        "django/forms/widgets/input.html resolves to an overridden template, or the engine's "
        "include/for/if/with tags or stringformat/safe filters are replaced."
    )
