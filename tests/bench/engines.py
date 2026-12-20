"""Stock Django vs dj-fresco vs other template engines, on forms, the admin and plain templates.

    just bench-engines-setup     # once: a venv per engine, in .cache/engines/
    just bench-engines [TEXT]    # only engines with TEXT in their name (stock always runs)

Two groups: engines that run Django templates unchanged, whose HTML must equal stock's, and
engines that need the templates rewritten, which are only a reference point (no forms or admin).

Each engine runs in its own process and venv: the two Rust projects share an import name, so they
can't be installed together. Setup builds two of them from source, which needs Rust (LilyFirefly/
django-rusty-templates) and a C compiler (oliverhaas/django-templates-cythonized). An engine that
isn't installed is skipped. Versions are pinned below; update them when you re-measure.
"""

import atexit
import datetime as dt
import decimal
import html
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENVS = ROOT / ".cache" / "engines"

DJANGO = "django.template.backends.django.DjangoTemplates"
RUSTY = "django_rusty_templates.RustyTemplates"
CYTHON = "django_templates_cythonized.backend.CythonizedTemplates"
CYTHON_FORMS = "django_templates_cythonized.backend.CythonizedFormRenderer"
# Django's default: forms have their own stock engine, whatever renders the page.
OWN_ENGINE = "django.forms.renderers.DjangoTemplates"
PAGE_ENGINE = "django.forms.renderers.TemplatesSetting"


@dataclass(frozen=True)
class Engine:
    name: str
    backend: str = DJANGO
    venv: str | None = None  # None: the project's own .venv
    requirement: str | None = None
    form_renderer: str = OWN_ENGINE
    fresco: bool = False
    rewrite: str | None = None  # "jinja2" or "minijinja": the templates are ports


LILY = "LilyFirefly/django-rusty-templates"
JEFF = "jefftriplett/django-rusty-templates-agentic"
OLIVER = "oliverhaas/django-templates-cythonized"
LILY_REQ = f"git+https://github.com/{LILY}@a92fc82"
JEFF_REQ = "django-rusty-templates-agentic==2026.12.2"
# Not the 0.1.0 release: it can't render the Django 6.1 admin.
OLIVER_REQ = f"git+https://github.com/{OLIVER}@f7b8d37"

ENGINES = [
    Engine("stock Django"),
    Engine("dj-fresco", fresco=True),
    Engine(LILY, RUSTY, "lilyfirefly", LILY_REQ, PAGE_ENGINE),
    Engine(JEFF, RUSTY, "jefftriplett", JEFF_REQ, PAGE_ENGINE),
    Engine(f"{JEFF} + dj-fresco", RUSTY, "jefftriplett", JEFF_REQ, fresco=True),
    Engine(OLIVER, CYTHON, "oliverhaas", OLIVER_REQ, CYTHON_FORMS),
    Engine(f"{OLIVER} + dj-fresco", CYTHON, "oliverhaas", OLIVER_REQ, fresco=True),
    Engine("pallets/jinja", venv="jinja", requirement="jinja2==3.1.6", rewrite="jinja2"),
    Engine(
        "mitsuhiko/minijinja", venv="jinja", requirement="minijinja==3.1.0", rewrite="minijinja"
    ),
]

TEMPLATES = {
    "base.html": (
        "<html><head><title>{% block title %}x{% endblock %}</title></head><body>"
        "{% include 'nav.html' %}{% block content %}{% endblock %}"
        "<footer>{% block footer %}f{% endblock %}</footer></body></html>"
    ),
    "nav.html": (
        "<nav>{% for link in links %}<a href='{{ link.url }}'>{{ link.title }}</a>{% endfor %}</nav>"
    ),
    "page.html": (
        "{% extends 'base.html' %}{% block title %}{{ title }}{% endblock %}"
        "{% block content %}<table>{% for r in rows %}"
        "<tr class='{% if forloop.first %}first{% endif %}'>"
        "<td><a href='{% url 'admin:testapp_item_change' r.id %}'>{{ r.name }}</a></td>"
        "<td>{{ r.price }}</td><td>{{ r.category.name }}</td><td>{{ r.created|date:'Y-m-d' }}</td>"
        "<td>{% if r.id > 5 %}yes{% else %}no{% endif %}</td></tr>"
        "{% endfor %}</table>{% endblock %}"
    ),
    "date.html": (
        "{% for r in rows %}<tr><td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.price }}</td>"
        "<td>{{ r.created|date:'Y-m-d H:i' }}</td></tr>\n{% endfor %}"
    ),
    "plain.html": (
        "{% for r in rows %}<tr><td>{{ r.id }}</td><td>{{ r.name }}</td><td>{{ r.price }}</td>"
        "</tr>\n{% endfor %}"
    ),
}
PAGES = {
    "page: extends, include, 50 links and dates": "page.html",
    "template: 50 rows + |date": "date.html",
    "template: 50 rows, plain": "plain.html",
}
ADMIN = {
    "admin: changelist, 100 rows": "/admin/testapp/item/",
    "admin: changelist, 50 rows, list_editable": "/admin/testapp/gadget/",
    "admin: change form with inlines": "/admin/testapp/gadget/1/change/",
}
CSRF = re.compile(r'(name="csrfmiddlewaretoken" value=")[^"]+"')


def to_jinja(source):
    source = source.replace("forloop.first", "loop.first")
    source = re.sub(r"\{% url ('[^']+') (\S+) %\}", r"{{ url(\1, \2) }}", source)
    return re.sub(r"\|date:('[^']+')", r"|date(\1)", source)


# --- one engine, in its own process ----------------------------------------------


def child(engine):
    from testapp import settings as testapp

    extra = {}
    if engine.rewrite is None:
        # Files and default loaders: oliverhaas/django-templates-cythonized only works with its own
        # loaders, which it picks when none are listed.
        folder = tempfile.mkdtemp()
        atexit.register(shutil.rmtree, folder)
        for name, source in TEMPLATES.items():
            Path(folder, name).write_text(source)
        processors = ["request", "auth", "messages"]
        modules = [
            "django.template.context_processors",
            "django.contrib.auth.context_processors",
            "django.contrib.messages.context_processors",
        ]
        extra = {
            "FORM_RENDERER": engine.form_renderer,
            "TEMPLATES": [
                {
                    "BACKEND": engine.backend,
                    "DIRS": [folder],
                    "APP_DIRS": True,
                    "OPTIONS": {
                        "context_processors": [
                            f"{m}.{p}" for m, p in zip(modules, processors, strict=True)
                        ],
                    },
                }
            ],
        }
    apps = testapp.APPS_FAST if engine.fresco else testapp.APPS_STOCK
    testapp.configure(["django.forms", *apps], **extra)
    if engine.fresco:
        import dj_fresco

        assert dj_fresco.is_installed(), dj_fresco.stats()
    cases = template_cases(engine)
    if engine.rewrite is None:
        cases = {**form_cases(), **admin_cases(), **cases}
    out = {}
    for label, fn in cases.items():
        try:
            output = str(fn())
        except Exception as e:  # reported, not fatal
            out[label] = {"error": f"{type(e).__name__}: {_first_words(str(e))}"}
            continue
        out[label] = {"us": _best_us(fn), "html": CSRF.sub(r'\1"', output)}
    print(json.dumps(out))


def template_cases(engine):
    rows = [
        {
            "id": i,
            "name": f"Item <{i}>",
            "price": decimal.Decimal("9.99") + i,
            "created": dt.datetime(2026, 1, 1, 12, i % 60),
            "category": {"name": "Books & more"},
        }
        for i in range(50)
    ]
    links = [{"url": f"page-{i}", "title": f"Page {i}"} for i in range(8)]
    context = {"title": "Items", "links": links, "rows": rows}
    render = _ported(engine.rewrite) if engine.rewrite else _django
    return {label: lambda name=name: render(name, context) for label, name in PAGES.items()}


def _django(name, context):
    from django.template.loader import get_template

    return get_template(name).render(context)


def _ported(library):
    from django.template.defaultfilters import date
    from django.urls import reverse

    sources = {name: to_jinja(source) for name, source in TEMPLATES.items()}

    def url(name, *args):
        return reverse(name, args=args)

    if library == "jinja2":
        import jinja2

        env = jinja2.Environment(
            loader=jinja2.DictLoader(sources), autoescape=True, keep_trailing_newline=True
        )
        env.globals["url"] = url
        env.filters["date"] = date
        return lambda name, context: env.get_template(name).render(context)
    import minijinja

    env = minijinja.Environment(loader=sources.get, keep_trailing_newline=True)
    env.add_global("url", url)
    env.add_filter("date", date)
    return lambda name, context: env.render_template(name, **context)


def form_cases():
    from django import forms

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

    select = forms.Select(choices=[(i, f"Choice {i}") for i in range(51)])
    return {
        "TextInput.render": lambda: forms.TextInput(attrs={"class": "v"}).render("name", "hello"),
        "Select, 51 options": lambda: select.render("c", 7),
        "str(form), 8 fields": lambda: str(Form()),
    }


def admin_cases():
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.test import Client

    from testapp.models import Category, Gadget, Item, Part

    call_command("migrate", verbosity=0, run_syncdb=True)
    now = dt.datetime(2026, 1, 2, 3, 4, tzinfo=dt.UTC)
    books = Category.objects.create(name="Books")
    Item.objects.bulk_create(
        Item(name=f"Item {i}", price=decimal.Decimal(i), created=now, category=books)
        for i in range(100)
    )
    Gadget.objects.bulk_create(
        Gadget(name=f"Gadget {i}", status="on", created=now, category=books) for i in range(50)
    )
    gadget = Gadget.objects.get(pk=1)
    Part.objects.bulk_create(Part(gadget=gadget, label=f"Part {i}") for i in range(5))
    client = Client()
    client.force_login(get_user_model().objects.create_superuser("a", "a@example.com", "x"))

    def get(url):
        response = client.get(url)
        assert response.status_code == 200, response.status_code
        return response.content.decode()

    return {label: lambda url=url: get(url) for label, url in ADMIN.items()}


def _first_words(message):
    # The Rust engines draw source excerpts in boxes; keep the leading text.
    text = " ".join(re.sub(r"[×│╭╰─·┬]+", " ", message).split())
    return text.split(" [")[0][:60]


def _best_us(fn, rounds=9):
    n = 1
    while True:  # calibrate to at least 30 ms per round
        s = time.perf_counter()
        for _ in range(n):
            fn()
        if time.perf_counter() - s > 0.03:
            break
        n *= 2
    best = float("inf")
    for _ in range(rounds):
        s = time.perf_counter()
        for _ in range(n):
            fn()
        best = min(best, (time.perf_counter() - s) / n)
    return best * 1e6


# --- setup and report --------------------------------------------------------------


def python(engine):
    return VENVS / engine.venv / "bin" / "python" if engine.venv else Path(sys.executable)


def setup(wanted):
    import django

    failed = []
    for engine in ENGINES:
        if engine.requirement is None or "+" in engine.name or wanted not in engine.name:
            continue
        print(f"{engine.name}: {engine.requirement}", flush=True)
        if not python(engine).exists():
            venv = ["uv", "venv", "-q", "--python", sys.executable, str(VENVS / engine.venv)]
            subprocess.run(venv, check=True)
        install = ["uv", "pip", "install", "-q", "--python", str(python(engine))]
        packages = [f"django=={django.get_version()}", engine.requirement]
        if subprocess.run([*install, *packages], check=False).returncode:
            failed.append(engine.name)
    if failed:
        sys.exit(f"not installed: {', '.join(failed)}")


def run(engine):
    """The child's results, or None if the engine isn't installed."""
    if not python(engine).exists():
        return None
    r = subprocess.run(
        [str(python(engine)), __file__, "--child", engine.name],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT / "tests")])},
    )
    if r.returncode != 0:
        sys.exit(f"{engine.name} failed:\n{r.stderr}")
    return json.loads(r.stdout.strip().splitlines()[-1])


def main(wanted):
    import django

    results = {}
    for engine in ENGINES:
        if engine is not ENGINES[0] and wanted not in engine.name:
            continue
        print(f"running {engine.name}", file=sys.stderr, flush=True)
        results[engine] = run(engine)
    for engine, result in results.items():
        if result is None:
            print(f"{engine.name}: not installed, skipped (just bench-engines-setup)")
    results = {engine: r for engine, r in results.items() if r is not None}
    stock = results[ENGINES[0]]
    today = dt.datetime.now().astimezone().date()
    version = sys.version.split()[0]
    print(f"{today}, Django {django.get_version()}, Python {version}; best of 9, µs")
    differs = False
    for label, base in stock.items():
        print(f"\n{label}")
        for engine, result in results.items():
            got = result.get(label)
            if got is None:
                continue
            name = f"{engine.name} (templates rewritten)" if engine.rewrite else engine.name
            if "error" in got:
                print(f"  {name:62} {got['error']}")
                continue
            # MiniJinja escapes "/" too, so ports are compared by what a browser would show.
            same = got["html"] == base["html"] or (
                engine.rewrite and html.unescape(got["html"]) == html.unescape(base["html"])
            )
            differs |= not same
            note = "" if same else "  HTML DIFFERS"
            print(f"  {name:62} {got['us']:9.1f}  {base['us'] / got['us']:5.2f}x{note}")
    sys.exit(1 if differs else 0)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--child"]:
        child(next(e for e in ENGINES if e.name == args[1]))
    elif args[:1] == ["--setup"]:
        setup(args[1] if len(args) > 1 else "")
    else:
        main(args[0] if args else "")
