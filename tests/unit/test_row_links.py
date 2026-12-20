"""The admin changelist's row links (ChangeList.url_for_result) vs stock."""

import contextlib
import functools
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
from django.conf.urls.i18n import i18n_patterns
from django.contrib.admin import utils
from django.contrib.admin.views import main
from django.contrib.admin.views.main import ChangeList
from django.test import override_settings
from django.urls import (
    clear_url_caches,
    get_script_prefix,
    include,
    path,
    re_path,
    register_converter,
    set_script_prefix,
)
from django.urls.converters import IntConverter
from django.utils import translation
from helpers import assert_same_as_stock, examples, outcome
from hypothesis import given, settings
from hypothesis import strategies as st

import dj_fresco
from dj_fresco import row_links


class Hex(IntConverter):
    """One digit comes out the same, so the first URL alone doesn't show the difference."""

    def to_url(self, value):
        return f"{value:x}"


register_converter(Hex, "fresco_hex")


def view(request, **kwargs):
    raise NotImplementedError


def urlconf(*change, wrap=None, app="admin", namespace=None):
    """A URLconf whose admin has these patterns for the model's change page."""
    admin = path("ad min/é/", include((list(change), app), namespace=namespace))
    patterns = wrap(admin) if wrap else [admin]
    return type("Urls", (), {"urlpatterns": patterns})


NAME = "app_model_change"
DEFAULT = path("<path:object_id>/change/", view, name=NAME)
STOCK_ADMIN = urlconf(DEFAULT)


def changelist(site="admin", cls=ChangeList):
    cl = object.__new__(cls)
    cl.opts = SimpleNamespace(app_label="app", model_name="model")
    cl.pk_attname = "id"
    cl.model_admin = SimpleNamespace(admin_site=SimpleNamespace(name=site))
    return cl


def link(pk, **kwargs):
    return changelist(**kwargs).url_for_result(SimpleNamespace(id=pk))


@contextlib.contextmanager
def count_reverse():
    """Calls that went to reverse(), which the fast path doesn't make."""
    calls = []
    real = row_links._reverse

    def spy(*args):
        calls.append(args)
        return real(*args)

    with mock.patch.object(row_links, "_reverse", spy):
        yield calls


def same(pk, **kwargs):
    """Compare once the link for a one-digit key has been worked out."""
    outcome(lambda: link(5, **kwargs))
    return assert_same_as_stock_warm(lambda: link(pk, **kwargs), lambda: link(5, **kwargs))


def assert_same_as_stock_warm(fn, warm):
    # stock() reinstalls with empty caches, so the next call has to warm up again.
    outcome(warm)
    return assert_same_as_stock(fn)


FAST = {
    "path": urlconf(DEFAULT),
    "int": urlconf(path("<int:pk>/", view, name=NAME)),
    "slug": urlconf(path("x/<slug:pk>", view, name=NAME)),
    "str": urlconf(path("<str:pk>/é +(.)/", view, name=NAME)),
    "two patterns": urlconf(re_path(r"^(?P<a>[0-9])/$", view, name=NAME), DEFAULT),
    "extra arguments": urlconf(path("<int:pk>/", view, {"extra": 1}, name=NAME)),
}
NOT_FAST = {
    "custom converter": urlconf(path("<fresco_hex:pk>/", view, name=NAME)),
    "narrow regex": urlconf(re_path(r"^(?P<pk>[0-9])/$", view, name=NAME)),
    # The key's own pattern takes any integer, but the one above it refuses some.
    "lookahead": urlconf(re_path(r"^(?!10/)", include([path("<int:pk>/", view, name=NAME)]))),
    "unnamed group": urlconf(re_path(r"^([0-9]+)/$", view, name=NAME)),
    "optional group": urlconf(re_path(r"^(?:(?P<pk>[0-9]+)/)?$", view, name=NAME)),
    "percent": urlconf(path("50%/<int:pk>/", view, name=NAME)),
    "two arguments": urlconf(path("<int:a>/<int:b>/", view, name=NAME)),
    "no argument": urlconf(path("x/", view, name=NAME)),
    "missing": urlconf(path("x/", view, name="other")),
}
KEYS = [0, 5, 10, 123456789012, -1, True, None, 1.5, "7", "a_b/c?é", "", utils.quote("a/b")]


@pytest.mark.parametrize("name", FAST)
def test_integer_keys_are_fast(name):
    with override_settings(ROOT_URLCONF=FAST[name]):
        link(5)
        with count_reverse() as calls:
            for pk in (0, 5, 10, 123456789012):
                link(pk)
        assert not calls
        for pk in KEYS:
            same(pk)


@pytest.mark.parametrize("name", NOT_FAST)
def test_other_url_patterns_go_to_reverse(name):
    with override_settings(ROOT_URLCONF=NOT_FAST[name]):
        outcome(lambda: link(5))
        with count_reverse() as calls:
            outcome(lambda: link(10))
        assert len(calls) == 1
        for pk in KEYS:
            same(pk)


@given(pk=st.one_of(st.integers(), st.text(max_size=8)), name=st.sampled_from([*FAST, *NOT_FAST]))
@settings(max_examples=examples(60), deadline=None)
def test_fuzz_keys(pk, name):
    with override_settings(ROOT_URLCONF={**FAST, **NOT_FAST}[name]):
        same(pk)


@pytest.mark.parametrize("prefix", ["/", "/app/", "/a%b/", "/é x/", "//x/"])
def test_script_prefix(prefix):
    before = get_script_prefix()
    with override_settings(ROOT_URLCONF=STOCK_ADMIN):
        link(5)
        try:
            set_script_prefix(prefix)
            assert_same_as_stock(lambda: link(10))
            same(10)
        finally:
            set_script_prefix(before)


def test_language_prefix():
    with override_settings(ROOT_URLCONF=urlconf(DEFAULT, wrap=i18n_patterns)):
        for lang in ("en", "de", "fr"):
            with translation.override(lang):
                link(5)
        for lang in ("de", "fr", "en"):
            with translation.override(lang):
                assert f"/{lang}/" in link(10)
                same(10)


@pytest.mark.parametrize("site", ["admin", "other", "third", "a:b", ""])
def test_admin_sites(site):
    both = type(
        "Urls",
        (),
        {
            "urlpatterns": [
                path("one/", include(([DEFAULT], "admin"), namespace="other")),
                path("two/", include(([DEFAULT], "admin"), namespace="third")),
            ]
        },
    )
    for conf in (both, STOCK_ADMIN, urlconf(DEFAULT, app="app", namespace="admin")):
        with override_settings(ROOT_URLCONF=conf):
            same(10, site=site)


def test_changed_urls_are_seen():
    conf = urlconf(DEFAULT)
    with override_settings(ROOT_URLCONF=conf):
        link(5)
        conf.urlpatterns = [path("new/", include(([DEFAULT], "admin")))]
        clear_url_caches()
        assert link(10) == "/new/10/change/"


@pytest.mark.parametrize("name", ["reverse", "quote"])
def test_replaced_helper_is_used(name):
    with override_settings(ROOT_URLCONF=STOCK_ADMIN):
        link(5)
        with mock.patch.object(main, name, return_value="replaced") as replaced:
            assert "replaced" in link(10)
        assert replaced.call_count == 1


def test_wrong_link_is_never_kept():
    with override_settings(ROOT_URLCONF=STOCK_ADMIN):
        expected = link(5)
        row_links._LINKS.clear()
        with mock.patch.object(row_links, "_ends", return_value=("/wrong/", "/")):
            assert link(5) == link(5) == expected
        assert not row_links._LINKS


def test_overriding_subclass_is_unaffected():
    class Custom(ChangeList):
        def url_for_result(self, result):
            return "custom:" + super().url_for_result(result)

    with override_settings(ROOT_URLCONF=STOCK_ADMIN):
        assert same(10, cls=Custom)[1].startswith("custom:/")


def test_key_is_read_once():
    class Row:
        reads = 0

        @property
        def id(self):
            self.reads += 1
            return 5

    with override_settings(ROOT_URLCONF=STOCK_ADMIN):
        for _ in range(2):
            row = Row()
            changelist().url_for_result(row)
            assert row.reads == 1


def test_caches_are_bounded():
    with override_settings(ROOT_URLCONF=STOCK_ADMIN), mock.patch.object(row_links, "_MAX_LINKS", 2):
        before = get_script_prefix()
        try:
            for i in range(5):
                set_script_prefix(f"/{i}/")
                link(5)
        finally:
            set_script_prefix(before)
        assert len(row_links._LINKS) <= 2


def test_another_librarys_patch_is_left_alone():
    dj_fresco.uninstall()
    stock = ChangeList.url_for_result

    @functools.wraps(stock)
    def theirs(self, result):
        return "theirs"

    with mock.patch.object(ChangeList, "url_for_result", theirs):
        dj_fresco.install()
        assert link(5) == "theirs"
        dj_fresco.uninstall()
    assert ChangeList.url_for_result is stock


def test_uninstall_restores_stock():
    fast = ChangeList.url_for_result
    assert fast is row_links.url_for_result
    dj_fresco.uninstall()
    assert ChangeList.url_for_result is row_links.STOCK_URL_FOR_RESULT
    # A reference kept from before behaves as stock.
    with override_settings(ROOT_URLCONF=STOCK_ADMIN):
        assert fast(changelist(), SimpleNamespace(id=5)) == link(5)


EARLY = """
import sys
sys.path[:0] = {paths!r}
import dj_fresco
dj_fresco.install(["ROW_LINKS"], ignore_test_instrumentation=False, allow_untested_django=False)
from dj_fresco import row_links
assert not row_links._ON
from testapp.settings import APPS_FAST, APPS_STOCK, configure
configure({apps})
{then}
assert row_links._ON
assert dj_fresco.stats()["self_test"] == {{"ROW_LINKS": None}}
assert row_links._LINKS  # so it was tested while on
"""


@pytest.mark.parametrize(
    "apps, then", [("APPS_FAST", ""), ("APPS_STOCK", "dj_fresco.run_self_test()")]
)
def test_install_from_a_settings_module(apps, then):
    root = Path(__file__).resolve().parents[2]
    code = EARLY.format(paths=[str(root / "src"), str(root / "tests")], apps=apps, then=then)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
