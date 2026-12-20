"""Django configuration shared by the test and bench suites.

In-memory SQLite, the admin, and a DjangoTemplates engine with the cached loader
(Django's default when DEBUG is False). `configure(apps)` runs django.setup() once
per process; tests/unit and tests/bench pass different app lists, so run them in
separate pytest invocations.
"""

from pathlib import Path

import django
from django.conf import settings

HERE = Path(__file__).parent


def configure(installed_apps, **extra):
    if settings.configured:
        if list(settings.INSTALLED_APPS) != list(installed_apps):
            raise RuntimeError(
                "tests/unit and tests/bench need different Django settings; "
                "run them in separate pytest invocations"
            )
        return
    options = {
        "DEBUG": False,
        "DATABASES": {
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": "file:djfresco?mode=memory&cache=shared",
            }
        },
        "INSTALLED_APPS": list(installed_apps),
        "MIDDLEWARE": [
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.middleware.common.CommonMiddleware",
            "django.middleware.csrf.CsrfViewMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.contrib.messages.middleware.MessageMiddleware",
        ],
        "ROOT_URLCONF": "testapp.urls",
        "TEMPLATES": [
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "DIRS": [HERE / "templates"],
                "APP_DIRS": True,
                "OPTIONS": {
                    "context_processors": [
                        "django.template.context_processors.request",
                        "django.contrib.auth.context_processors.auth",
                        "django.contrib.messages.context_processors.messages",
                    ]
                },
            }
        ],
        "USE_TZ": True,
        "TIME_ZONE": "America/Chicago",
        "USE_I18N": True,
        "LANGUAGE_CODE": "en-us",
        "SECRET_KEY": "x",
        "STATIC_URL": "/static/",
        "ALLOWED_HOSTS": ["*"],
        "DEFAULT_AUTO_FIELD": "django.db.models.BigAutoField",
        "PASSWORD_HASHERS": ["django.contrib.auth.hashers.MD5PasswordHasher"],
    }
    settings.configure(**{**options, **extra})
    django.setup()


APPS_STOCK = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "testapp",
]
APPS_FAST = [*APPS_STOCK[:-1], "dj_fresco", "testapp"]


def create_data(n_items=100):
    """Create the tables and n_items Items (plus a superuser 'admin')."""
    from django.contrib.auth import get_user_model
    from django.core.management import call_command

    call_command("migrate", run_syncdb=True, verbosity=0)
    from decimal import Decimal

    from testapp.models import Category, Item

    if Item.objects.exists():
        return
    cats = [Category.objects.create(name=f"cat {i}") for i in range(5)]
    import datetime as dt

    base = dt.datetime(2026, 3, 8, 7, 30, 15, 123456, tzinfo=dt.UTC)
    Item.objects.bulk_create(
        Item(
            name=f"item {i} <&>",
            price=Decimal(f"{i * 137.5 + 1234.25:.2f}"),
            created=base + dt.timedelta(hours=7 * i, minutes=13 * i),
            category=cats[i % len(cats)],
        )
        for i in range(n_items)
    )
    User = get_user_model()
    User.objects.create_superuser("admin", "a@example.com", "pw")
    _create_gadgets(cats, base)


def _create_gadgets(cats, base):
    import datetime as dt

    from testapp.models import Gadget, Part, Tag

    tags = [Tag.objects.create(name=f"tag {i} <&>") for i in range(4)]
    rows = [
        ("plain", "", "", 1, None, None, None),
        (
            "notes <&>",
            "line 1\n<b>line</b> & 2\n",
            "paused",
            2,
            dt.date(2026, 1, 2),
            dt.time(9, 5),
            True,
        ),
        ("dead", "  padded  ", "dead", 1, dt.date(1999, 12, 31), dt.time(23, 59, 59), False),
    ]
    for i, (name, notes, status, size, released, opens, active) in enumerate(rows):
        g = Gadget.objects.create(
            name=name,
            notes=notes,
            status=status,
            size=size,
            released=released,
            opens=opens,
            created=base + dt.timedelta(days=i),
            active=active,
            category=cats[i % len(cats)],
        )
        g.tags.set(tags[: i + 1])
        Part.objects.create(gadget=g, label=f"part <{i}>", note="n & n", qty=i + 1)
