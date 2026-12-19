"""Whole admin pages: byte-identical with and without dj_fresco."""

import re

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from django.test.utils import override_settings
from django.utils import translation
from helpers import count_template_renders, stock

from testapp.models import Gadget, Item

CSRF = re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"')


@pytest.fixture
def client():
    c = Client()
    c.force_login(get_user_model().objects.get(username="admin"))
    return c


def page(client, url):
    r = client.get(url)
    assert r.status_code == 200, (url, r.status_code)
    # The CSRF token is re-masked randomly on every render.
    return CSRF.sub(b"CSRF", r.content)


URLS = [
    "/admin/testapp/item/",
    "/admin/testapp/item/?q=item+1",
    "/admin/testapp/item/?category__id__exact=2&o=-3",
    "/admin/testapp/item/add/",
    "/admin/",
    "/items/",
]


@pytest.mark.parametrize("url", URLS)
@pytest.mark.parametrize("lang", ["en", "de"])
def test_pages_identical(client, url, lang):
    with translation.override(lang):
        fast = page(client, url)
        with stock():
            slow = page(client, url)
    assert fast == slow


def test_change_form_identical(client):
    url = f"/admin/testapp/item/{Item.objects.order_by('pk').first().pk}/change/"
    fast = page(client, url)
    with stock():
        slow = page(client, url)
    assert fast == slow


@pytest.mark.parametrize("sep", [True, False])
def test_changelist_with_thousand_separator(client, sep):
    with override_settings(USE_THOUSAND_SEPARATOR=sep):
        fast = page(client, URLS[0])
        with stock():
            slow = page(client, URLS[0])
    assert fast == slow


def _gadget_urls():
    pks = list(Gadget.objects.order_by("pk").values_list("pk", flat=True))
    return [
        "/admin/testapp/gadget/",
        "/admin/testapp/gadget/?status__exact=paused",
        "/admin/testapp/gadget/add/",
        *(f"/admin/testapp/gadget/{pk}/change/" for pk in pks),
    ]


@pytest.mark.parametrize("lang", ["en", "de"])
def test_gadget_pages_identical(client, lang):
    """Select (grouped, lazy labels, ModelChoice), SelectMultiple with
    filter_horizontal, Textarea, admin date/time/split widgets, labels, empty
    error lists, an inline and list_editable."""
    with translation.override(lang):
        for url in _gadget_urls():
            fast = page(client, url)
            with stock():
                slow = page(client, url)
            assert fast == slow, url


def test_gadget_change_form_with_errors_identical(client):
    """A failed POST: non-empty error lists (stock) next to empty ones (fast)."""
    pk = Gadget.objects.order_by("pk").first().pk
    url = f"/admin/testapp/gadget/{pk}/change/"
    data = {"name": "", "size": "9", "created_0": "bad", "created_1": "", "category": "999"}
    data.update({"part_set-TOTAL_FORMS": "0", "part_set-INITIAL_FORMS": "0"})

    def post():
        r = client.post(url, data)
        assert r.status_code == 200
        return CSRF.sub(b"CSRF", r.content)

    fast = post()
    with stock():
        slow = post()
    assert fast == slow
    assert b'class="errorlist' in fast


@pytest.mark.parametrize("which", ["changelist", "item", "gadget-change", "gadget-add"])
def test_admin_pages_render_no_covered_templates(client, which):
    from dj_fresco.widgets import TEMPLATES

    url = {
        "changelist": URLS[0],
        "item": f"/admin/testapp/item/{Item.objects.order_by('pk').first().pk}/change/",
        "gadget-change": _gadget_urls()[3 + 1],
        "gadget-add": "/admin/testapp/gadget/add/",
    }[which]
    with count_template_renders() as calls:
        page(client, url)
    assert [c for c in calls if c in TEMPLATES] == []
    # ...where stock renders them by the dozen.
    with stock(), count_template_renders() as calls:
        page(client, url)
    assert len([c for c in calls if c in TEMPLATES]) >= 10
