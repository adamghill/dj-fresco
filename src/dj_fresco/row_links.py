"""The admin changelist's row links: `ChangeList.url_for_result()`.

Stock calls `reverse()` for every row, though only the primary key differs. Here the text before
and after the key is worked out once per (URLconf, script prefix, language, site, model), and an
integer key is put between them. `reverse()` itself isn't touched, so no other caller pays.

The text is kept only if the change URL's regex is exactly what `path()` builds from fixed text
and one of Django's own converters that match any digits. Then every non-negative integer
matches, and needs no quoting. The first URL is also compared with `reverse()`'s.

Anything else goes to `reverse()` as in stock: other key types, other URL patterns, a
replaced `reverse` or `quote`. A subclass that overrides `url_for_result()` isn't affected.
"""

import re
from typing import Any
from urllib.parse import quote as url_quote

from django.apps import apps
from django.urls import base as urls_base
from django.urls import converters as url_converters
from django.urls import get_resolver, get_script_prefix, get_urlconf, reverse
from django.urls.resolvers import URLResolver, get_ns_resolver
from django.utils.http import RFC3986_SUBDELIMS
from django.utils.translation import get_language

_ON: bool = False

STOCK_REVERSE = reverse
STOCK_URL_FOR_RESULT: Any = None  # set by install(), like the two below: they need the admin
STOCK_QUOTE: Any = None
_main: Any = None

_DIGIT_CONVERTERS = frozenset(
    (
        url_converters.IntConverter,
        url_converters.StringConverter,
        url_converters.SlugConverter,
        url_converters.PathConverter,
    )
)
_LINKS: dict = {}  # (urlconf, prefix, language, site, app, model) -> (resolver, head, tail)
_MAX_LINKS = 1024
_NO_LINK: set = set()  # (site, app, model) whose change URL isn't one we can build


def url_for_result(self, result):
    """django.contrib.admin.views.main.ChangeList.url_for_result"""
    if not _ON:
        return STOCK_URL_FOR_RESULT(self, result)
    pk = getattr(result, self.pk_attname)
    opts = self.opts
    site = self.model_admin.admin_site.name
    if type(pk) is int and pk >= 0:
        model = (site, opts.app_label, opts.model_name)
        if model not in _NO_LINK and _main.reverse is STOCK_REVERSE and _main.quote is STOCK_QUOTE:
            urlconf = get_urlconf()
            prefix = get_script_prefix()
            key = (urlconf, prefix, get_language(), *model)
            link = _LINKS.get(key)
            # clear_url_caches() makes a new resolver.
            if link is not None and link[0] is get_resolver(urlconf):
                return f"{link[1]}{pk}{link[2]}"
            return _first(key, model, pk)
    return _reverse(site, opts.app_label, opts.model_name, pk)


def _reverse(site, app_label, model_name, pk):
    # Stock's body. The key has been read already, and reading it can run a query.
    return _main.reverse(
        "admin:%s_%s_change" % (app_label, model_name),  # noqa: UP031 - as stock formats it
        args=(_main.quote(pk),),
        current_app=site,
    )


def _first(key, model, pk):
    url = _reverse(*model, pk)
    resolver = get_resolver(key[0])
    ends = _ends(resolver, key[1], *model)
    if ends is None or f"{ends[0]}{pk}{ends[1]}" != url:
        if len(_NO_LINK) >= _MAX_LINKS:
            _NO_LINK.clear()
        _NO_LINK.add(model)
    else:
        if len(_LINKS) >= _MAX_LINKS:
            _LINKS.clear()
        _LINKS[key] = (resolver, *ends)
    return url


def _ends(resolver, prefix, site, app_label, model_name):
    """The change URL's text before and after the key, or None. Follows reverse()."""
    if type(resolver) is not URLResolver or type(site) is not str or ":" in site:
        return None
    sites = resolver.app_dict.get("admin", ())
    namespace = site if site in sites else "admin"
    if sites and namespace not in sites:
        namespace = sites[0]
    if namespace not in resolver.namespace_dict:
        return None
    pattern, resolver = resolver.namespace_dict[namespace]
    if pattern:
        converters = tuple(resolver.pattern.converters.items())
        resolver = get_ns_resolver(pattern, resolver, converters)
    if type(resolver) is not URLResolver:
        return None
    candidates = resolver.reverse_dict.getlist(f"{app_label}_{model_name}_change")
    if not candidates or not candidates[0][0]:
        return None
    # reverse() returns the first candidate that matches, so only the first matters.
    possibilities, regex, _, converters = candidates[0]
    route, params = possibilities[0]
    if len(params) != 1 or type(converters.get(params[0])) not in _DIGIT_CONVERTERS:
        return None
    name = params[0]
    before, found, after = route.partition(f"%({name})s")
    group = f"(?P<{name}>{converters[name].regex})"
    if (
        not found
        or "%" in before + after
        or regex not in {re.escape(before) + group + re.escape(after) + e for e in (r"\Z", r"\z")}
    ):
        return None
    safe = RFC3986_SUBDELIMS + "/~:@"
    head = url_quote(prefix + before, safe=safe)
    if head.startswith("//"):
        return None
    return head, url_quote(after, safe=safe)


def install(patches):
    global _ON, STOCK_URL_FOR_RESULT, STOCK_QUOTE, _main
    if not (apps.models_ready and apps.is_installed("django.contrib.admin")):
        return
    from django.contrib.admin import utils
    from django.contrib.admin.views import main

    current = main.ChangeList.__dict__.get("url_for_result")
    # Another library's version of any of these decides the URL, so leave it in charge.
    for fn, module in ((current, main), (STOCK_REVERSE, urls_base), (utils.quote, utils)):
        if getattr(fn, "__globals__", None) is not vars(module):
            return
    _main = main
    STOCK_URL_FOR_RESULT = current
    STOCK_QUOTE = utils.quote
    patches.set(main.ChangeList, "url_for_result", url_for_result)
    _ON = True


def is_patched():
    return _main is not None


def uninstall():
    global _ON, _main
    _ON = False
    _main = None
    _LINKS.clear()
    _NO_LINK.clear()
