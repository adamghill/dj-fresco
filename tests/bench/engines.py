"""Stock Django vs dj-fresco vs django-rusty-templates, on widgets, forms and
plain templates. Each engine runs in its own subprocess (settings differ); every
output is compared with stock's.

    just bench-engines

django-rusty-templates is optional (not on PyPI; needs a Rust toolchain):

    uv pip install git+https://github.com/LilyFirefly/django-rusty-templates.git

Rusty can't render Django's bundled form templates yet (no `stringformat`
filter or `{% with %}` tag); those rows print the error. The
"input-shaped template" row uses only features it supports, to estimate what it
would do for widgets.
"""

import datetime as dt
import decimal
import json
import re
import subprocess
import sys
import time
from pathlib import Path

MODES = ("stock", "fast", "rusty")

INPUT_SHAPED = (
    '<input type="{{ widget.type }}" name="{{ widget.name }}"'
    '{% if widget.value != None %} value="{{ widget.value }}"{% endif %}{% include "attrs.html" %}>'
)
ATTRS_SHAPED = (
    "{% for name, value in widget.attrs.items %}{% if value is not False %} {{ name }}"
    '{% if value is not True %}="{{ value }}"{% endif %}{% endif %}{% endfor %}'
)
ROWS_DATE = (
    "{% for r in rows %}<tr><td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.price }}</td>"
    '<td>{{ r.created|date:"Y-m-d H:i" }}</td></tr>\n{% endfor %}'
)
ROWS_PLAIN = "{% for r in rows %}<tr><td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.price }}</td></tr>\n{% endfor %}"


def child(mode):
    import django
    from django.conf import settings

    if mode == "rusty":
        try:
            import django_rusty_templates  # noqa: F401
        except ImportError:
            print(json.dumps(None))
            return
        backend = "django_rusty_templates.RustyTemplates"
    else:
        backend = "django.template.backends.django.DjangoTemplates"
    loaders = [
        (
            "django.template.loaders.locmem.Loader",
            {"input.html": INPUT_SHAPED, "attrs.html": ATTRS_SHAPED},
        ),
        "django.template.loaders.app_directories.Loader",
    ]
    settings.configure(
        INSTALLED_APPS=["django.contrib.contenttypes", "django.forms"],
        USE_I18N=False,
        USE_TZ=False,
        TEMPLATES=[
            {
                "BACKEND": backend,
                "NAME": "e",
                "OPTIONS": {"loaders": [("django.template.loaders.cached.Loader", loaders)]},
            }
        ],
        FORM_RENDERER="django.forms.renderers.TemplatesSetting",
    )
    django.setup()
    if mode == "fast":
        import dj_fresco

        dj_fresco.install()
    from django import forms
    from django.template import engines

    class Form(forms.Form):
        name = forms.CharField(max_length=100)
        email = forms.EmailField()
        age = forms.IntegerField()
        bio = forms.CharField(widget=forms.Textarea)
        kind = forms.ChoiceField(choices=[(i, f"Option {i}") for i in range(10)])
        size = forms.ChoiceField(
            choices=[("s", "S"), ("m", "M"), ("l", "L")], widget=forms.RadioSelect
        )
        agree = forms.BooleanField()
        when = forms.DateField()

    engine = engines["e"]
    select = forms.Select(choices=[(i, f"Choice {i}") for i in range(51)])
    text_ctx = forms.TextInput(attrs={"class": "v", "maxlength": 100}).get_context(
        "name", "hello", None
    )
    input_shaped = engine.get_template("input.html")
    rows = [
        {
            "id": i,
            "name": f"Item <{i}>",
            "price": decimal.Decimal("9.99") + i,
            "created": dt.datetime(2026, 1, 1, 12, i % 60),
        }
        for i in range(50)
    ]
    rows_date = engine.from_string(ROWS_DATE)
    rows_plain = engine.from_string(ROWS_PLAIN)
    cases = {
        "TextInput.render": lambda: forms.TextInput(attrs={"class": "v"}).render("name", "hello"),
        "Select, 51 options": lambda: select.render("c", 7),
        "RadioSelect, 3 options": lambda: forms.RadioSelect(
            choices=[("s", "S"), ("m", "M")]
        ).render("s", "m"),
        "str(form), 8 fields": lambda: str(Form()),
        "input-shaped template": lambda: input_shaped.render(text_ctx),
        "template: 50 rows + |date": lambda: rows_date.render({"rows": rows}),
        "template: 50 rows, plain": lambda: rows_plain.render({"rows": rows}),
    }
    out = {}
    for label, fn in cases.items():
        try:
            html = str(fn())
        except Exception as e:  # reported, not fatal
            out[label] = {"error": f"{type(e).__name__}: {_first_words(str(e))}"}
            continue
        out[label] = {"us": _best_us(fn), "html": html}
    print(json.dumps(out))


def _first_words(message):
    # Rusty's errors draw source excerpts in boxes; keep the leading text.
    text = " ".join(re.sub(r"[×│╭╰─·┬]+", " ", message).split())
    return text[:50]


def _best_us(fn, rounds=7):
    n = 1
    while True:  # calibrate to ~20 ms per round
        s = time.perf_counter()
        for _ in range(n):
            fn()
        if time.perf_counter() - s > 0.02:
            break
        n *= 2
    best = float("inf")
    for _ in range(rounds):
        s = time.perf_counter()
        for _ in range(n):
            fn()
        best = min(best, (time.perf_counter() - s) / n)
    return best * 1e6


def main():
    src = str(Path(__file__).resolve().parents[2] / "src")
    results = {}
    for mode in MODES:
        r = subprocess.run(
            [sys.executable, __file__, "--child", mode],
            capture_output=True,
            text=True,
            env={**__import__("os").environ, "PYTHONPATH": src},
        )
        if r.returncode != 0:
            sys.exit(f"{mode} failed:\n{r.stderr}")
        results[mode] = json.loads(r.stdout.strip().splitlines()[-1])
    if results["rusty"] is None:
        print(
            "django-rusty-templates not installed: its column is skipped (see this file's docstring).\n"
        )
    stock = results["stock"]
    print(f"{'case':28} {'stock µs':>9} {'dj-fresco':>22} {'rusty-templates':>22}")
    for label, base in stock.items():
        row = f"{label:28} {base['us']:9.1f}"
        for mode in ("fast", "rusty"):
            r = (results[mode] or {}).get(label)
            if r is None:
                row += f" {'-':>22}"
            elif "error" in r:
                row += f"  {r['error'][:60]}"
            else:
                same = "" if r["html"] == base["html"] else " DIFFERS"
                row += f" {r['us']:9.1f} µs ({base['us'] / r['us']:4.1f}x){same}"
        print(row)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--child":
        child(sys.argv[2])
    else:
        main()
