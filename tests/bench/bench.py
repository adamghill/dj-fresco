"""Before/after timings: stock Django vs dj_fresco, in one process.

    env -u PYTHONDONTWRITEBYTECODE .venv/bin/python tests/bench/bench.py [--quick] [--json out.json]

Each workload is timed with dj_fresco uninstalled (stock) and installed,
interleaved, best of R rounds. Also checks the two outputs are identical.
"""

import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent.parent / "src")]

from testapp.settings import APPS_FAST, configure, create_data

configure(APPS_FAST)
create_data(100)

import datetime as dt
from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.template import engines
from django.test import Client
from django.utils import dateformat, formats, html, timezone
from django.utils.functional import lazystr
from django.utils.safestring import SafeString
from django.utils.text import Truncator

import dj_fresco

QUICK = "--quick" in sys.argv
ROUNDS = 3 if QUICK else 7
CSRF = re.compile(rb'name="csrfmiddlewaretoken" value="[^"]+"')


def timeit(fn, n):
    for _ in range(max(1, n // 10)):
        fn()
    best = float("inf")
    for _ in range(ROUNDS):
        t = time.perf_counter()
        for _ in range(n):
            fn()
        best = min(best, (time.perf_counter() - t) / n)
    return best * 1e6


def compare(label, fn, n, normalize=lambda x: x):
    dj_fresco.uninstall()
    stock_out = normalize(fn())
    stock_us = timeit(fn, n)
    dj_fresco.install()
    fast_out = normalize(fn())
    fast_us = timeit(fn, n)
    assert stock_out == fast_out, f"{label}: outputs differ"
    return {"label": label, "stock_us": stock_us, "fast_us": fast_us, "speedup": stock_us / fast_us}


def main():
    client = Client()
    client.force_login(get_user_model().objects.get(username="admin"))
    rows = engines["django"].get_template("testapp/items.html")
    from testapp.models import Item

    items = list(Item.objects.order_by("id")[:50])
    row_no_date = engines["django"].from_string(
        "{% for i in items %}{{ i.id }} {{ i.name }} {{ i.price }}\n{% endfor %}"
    )

    def changelist():
        r = client.get("/admin/testapp/item/")
        assert r.status_code == 200
        return CSRF.sub(b"", r.content)

    aware = timezone.localtime(dt.datetime(2026, 3, 8, 7, 30, 15, tzinfo=dt.UTC))
    d = Decimal("12345.67")
    big = Decimal("1234567.89")
    cb = forms.CheckboxInput({"class": "action-select", "aria-label": "Select this object"})
    ti = forms.TextInput({"class": "vTextField", "maxlength": 100})

    from django.contrib.admin import widgets as admin_widgets
    from django.forms.utils import ErrorList

    from testapp.models import Gadget

    gadget = Gadget.objects.order_by("pk")[1]

    def change_form():
        r = client.get(f"/admin/testapp/gadget/{gadget.pk}/change/")
        assert r.status_code == 200
        return CSRF.sub(b"", r.content)

    select = forms.Select(choices=[("", "---------"), *((i, f"Category {i}") for i in range(50))])
    textarea = forms.Textarea({"rows": 10, "cols": 40})
    split = admin_widgets.AdminSplitDateTime()

    class LabelForm(forms.Form):
        name = forms.CharField(label="Name")

    bound = LabelForm()["name"]

    class ContactForm(forms.Form):
        name = forms.CharField(help_text="Your full name")
        email = forms.EmailField()
        kind = forms.ChoiceField(choices=[("q", "Question"), ("b", "Bug"), ("f", "Feedback")])
        contact_by = forms.ChoiceField(
            choices=[("e", "Email"), ("p", "Phone")], widget=forms.RadioSelect
        )
        interests = forms.MultipleChoiceField(
            choices=[(str(i), f"Interest {i}") for i in range(6)],
            widget=forms.CheckboxSelectMultiple,
            required=False,
        )
        message = forms.CharField(widget=forms.Textarea)
        subscribe = forms.BooleanField(required=False)
        token = forms.CharField(widget=forms.HiddenInput)

    radio = forms.RadioSelect(choices=[(i, f"Choice {i}") for i in range(4)])

    from types import SimpleNamespace

    from django.contrib import admin
    from django.contrib.admin.views.main import ChangeList

    links = object.__new__(ChangeList)
    links.opts, links.pk_attname, links.model_admin = Item._meta, "id", admin.site._registry[Item]
    int_row, text_row = SimpleNamespace(id=1234), SimpleNamespace(id="ab_12")

    lazy_text = lazystr("Book <12>")

    class Rich:
        def __html__(self):
            return "<b>"

    rich = Rich()
    ascii_text = "Some words " * 33
    accented = "Quelques mots é " * 23
    cell_class = SafeString(' class="field-name"')
    scale = 0.3 if QUICK else 1
    results = [
        compare("admin changelist, 100 rows (request)", changelist, int(60 * scale)),
        compare(
            "template: 50 rows id/name/price/date",
            lambda: rows.render({"items": items}),
            int(400 * scale),
        ),
        compare(
            "template: 50 rows without date",
            lambda: row_no_date.render({"items": items}),
            int(400 * scale),
        ),
        compare(
            "CheckboxInput.render (admin action)",
            lambda: cb.render("_selected_action", "12"),
            int(20000 * scale),
        ),
        compare("TextInput.render", lambda: ti.render("name", "hello"), int(20000 * scale)),
        compare("admin change form, Gadget (request)", change_form, int(60 * scale)),
        compare("Select.render, 51 options", lambda: select.render("c", 7), int(2000 * scale)),
        compare(
            "Textarea.render", lambda: textarea.render("t", "some <b>notes</b>"), int(20000 * scale)
        ),
        compare("AdminSplitDateTime.render", lambda: split.render("d", aware), int(10000 * scale)),
        compare("BoundField.label_tag", bound.label_tag, int(20000 * scale)),
        compare("RadioSelect.render, 4 options", lambda: radio.render("r", 2), int(5000 * scale)),
        compare("str(form), 8 fields", lambda: str(ContactForm()), int(1000 * scale)),
        compare("form.as_p(), 8 fields", lambda: ContactForm().as_p(), int(1000 * scale)),
        compare("form.as_table(), 8 fields", lambda: ContactForm().as_table(), int(1000 * scale)),
        compare("str(ErrorList()) (empty)", lambda: str(ErrorList()), int(50000 * scale)),
        compare(
            "dateformat.format 'Y-m-d H:i'",
            lambda: dateformat.format(aware, "Y-m-d H:i"),
            int(100000 * scale),
        ),
        compare(
            "date filter 'Y-m-d H:i'",
            lambda: formats.date_format(aware, "Y-m-d H:i"),
            int(100000 * scale),
        ),
        compare(
            "localize(datetime) DATETIME_FORMAT",
            lambda: formats.localize(aware),
            int(100000 * scale),
        ),
        compare(
            "format_html, a table cell",
            lambda: html.format_html("<td{}>{}</td>", cell_class, "Book <12>"),
            int(100000 * scale),
        ),
        compare("conditional_escape(int)", lambda: html.conditional_escape(5), int(100000 * scale)),
        compare("escape(lazy string)", lambda: html.escape(lazy_text), int(100000 * scale)),
        compare(
            "conditional_escape(__html__ object)",
            lambda: html.conditional_escape(rich),
            int(100000 * scale),
        ),
        compare(
            "Truncator.chars(80), ASCII text",
            lambda: Truncator(ascii_text).chars(80),
            int(20000 * scale),
        ),
        compare(
            "Truncator.chars(80), accented text",
            lambda: Truncator(accented).chars(80),
            int(20000 * scale),
        ),
        compare(
            "changelist row link, integer key",
            lambda: links.url_for_result(int_row),
            int(20000 * scale),
        ),
        compare(
            "changelist row link, text key (stock)",
            lambda: links.url_for_result(text_row),
            int(20000 * scale),
        ),
        compare("localize(Decimal)", lambda: formats.localize(d), int(100000 * scale)),
        compare(
            "number_format(int), grouped",
            lambda: formats.number_format(1234567, force_grouping=True),
            int(100000 * scale),
        ),
        compare(
            "number_format(Decimal, 2), grouped",
            lambda: formats.number_format(big, 2, force_grouping=True),
            int(100000 * scale),
        ),
        compare(
            "number_format(Decimal, 2)", lambda: formats.number_format(d, 2), int(100000 * scale)
        ),
    ]
    width = max(len(r["label"]) for r in results)
    print(f"{'workload':{width}s}  {'stock us':>10s}  {'fast us':>10s}  speedup")
    for r in results:
        print(
            f"{r['label']:{width}s}  {r['stock_us']:10.2f}  {r['fast_us']:10.2f}  {r['speedup']:6.2f}x"
        )
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
