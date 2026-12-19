"""Date/time formatting fast path vs stock."""

import contextlib
import datetime as dt
import zoneinfo

import pytest
from django.template import engines
from django.test.utils import override_settings
from django.utils import dateformat, formats, timezone, translation
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy
from helpers import assert_same_as_stock, count_stock_dateformat

from dj_fresco import dates

ALL_CHARS = "aAbcdDeEfFgGhHiIjlLmMnNoOPrsStTUuwWyYzZ"
NON_TZ_CHARS = "".join(c for c in ALL_CHARS if c not in "eIOTZr")

UTC = dt.UTC
CHICAGO = zoneinfo.ZoneInfo("America/Chicago")
KATHMANDU = zoneinfo.ZoneInfo("Asia/Kathmandu")

DATETIMES = [
    dt.datetime(2026, 3, 8, 7, 30, 15, 123456),
    dt.datetime(2026, 1, 1, 0, 0),
    dt.datetime(2026, 12, 31, 12, 0),
    dt.datetime(2026, 6, 15, 12, 5),
    dt.datetime(2026, 6, 15, 23, 59, 59, 999999),
    dt.datetime(5, 2, 3, 13, 1),  # year < 1000
    dt.datetime(9999, 12, 31, 23, 59),
    dt.datetime(2024, 2, 29, 11, 0),  # leap day
    dt.datetime(2026, 3, 8, 2, 30),  # Chicago spring-forward gap (imaginary)
    dt.datetime(2026, 11, 1, 1, 30),  # Chicago fall-back (ambiguous)
    dt.datetime(2026, 11, 1, 1, 30, fold=1),
    dt.datetime(2026, 3, 8, 7, 30, tzinfo=UTC),
    dt.datetime(2026, 11, 1, 1, 30, tzinfo=CHICAGO),
    dt.datetime(2026, 7, 4, 18, 45, tzinfo=KATHMANDU),
    dt.datetime(2026, 7, 4, 18, 45, tzinfo=dt.timezone(dt.timedelta(hours=-3, minutes=-30))),
]
DATES = [dt.date(2026, 3, 8), dt.date(1, 1, 1), dt.date(2024, 2, 29), dt.date(2026, 12, 28)]
TIMES = [dt.time(0, 0), dt.time(12, 0), dt.time(23, 5, 9, 7), dt.time(7, 30, tzinfo=UTC)]

FORMATS = [
    "Y-m-d H:i",
    "Y-m-d",
    "N j, Y, P",
    "jS F Y H:i",
    r"\Y\e\a\r: Y \\ \%",
    "100% d/m/y",
    "D, d M Y H:i:s",
    "l jS \\o\\f F Y h:i:s A",
    "c",
    "U",
    "W o L t z w",
    "",
    "no chars here!",
    "{} %s %(x)s %%",
    NON_TZ_CHARS,
    ALL_CHARS,
    "O",
    "e T Z I r",
    mark_safe("Y-m-d"),
]

LANGS = ["en", "de", "fr", "ru", "ja", "pl", "ar"]


def both_format(value, fmt):
    return assert_same_as_stock(lambda: dateformat.format(value, fmt))


@pytest.mark.parametrize("fmt", FORMATS)
def test_format_datetimes_dates(fmt):
    for v in DATETIMES + DATES:
        both_format(v, fmt)


@pytest.mark.parametrize("lang", LANGS)
def test_translated_chars(lang):
    with translation.override(lang):
        for v in DATETIMES[:6] + DATES[:2]:
            for fmt in ["N j, Y, P", "D l F M b E a A", NON_TZ_CHARS]:
                both_format(v, fmt)


@pytest.mark.parametrize("tz", ["UTC", "America/Chicago", "Asia/Kathmandu", "Pacific/Chatham"])
@pytest.mark.parametrize("use_tz", [True, False])
def test_time_zone_settings(tz, use_tz):
    with override_settings(TIME_ZONE=tz, USE_TZ=use_tz):
        for v in DATETIMES:
            for fmt in ["Y-m-d H:i", NON_TZ_CHARS, ALL_CHARS, "O e T"]:
                both_format(v, fmt)


def test_time_format():
    for v in TIMES + DATETIMES[:4] + DATES[:1]:
        for fmt in ["H:i", "P", "g:i a", "aAfgGhHisu", "d", "O", "", "u \\H"]:
            assert_same_as_stock(lambda v=v, fmt=fmt: dateformat.time_format(v, fmt))


def test_date_with_time_chars_raises_like_stock():
    out = both_format(dt.date(2026, 3, 8), "Y H")
    assert out[0] == "raise" and out[1] is TypeError


def test_fast_path_is_used():
    with count_stock_dateformat() as calls:
        dateformat.format(dt.datetime(2026, 3, 8, 7, 30), "Y-m-d H:i")
        dateformat.format(dt.datetime(2026, 3, 8, 7, 30, tzinfo=UTC), NON_TZ_CHARS)
        dateformat.format(dt.date(2026, 3, 8), "jS F Y")
        dateformat.time_format(dt.time(7, 30), "H:i P")
    assert calls == []


@pytest.mark.parametrize(
    "value,fmt",
    [
        (dt.datetime(2026, 3, 8, 7, 30), "O"),  # timezone char
        (dt.datetime(2026, 3, 8, 7, 30), "r"),
        (dt.date(2026, 3, 8), "H"),  # date + time char raises in stock
        (dt.datetime(2026, 3, 8, 7, 30), gettext_lazy("Y")),  # lazy format string
        ("2026-03-08", "Y"),  # not a date
    ],
)
def test_falls_back(value, fmt):
    with count_stock_dateformat() as calls, contextlib.suppress(Exception):
        dateformat.format(value, fmt)
    assert calls
    both_format(value, fmt)


def test_subclasses_fall_back():
    class FakeDT(dt.datetime):
        @property
        def day(self):
            return 99

    v = FakeDT(2026, 3, 8, 7, 30)
    with count_stock_dateformat() as calls:
        out = dateformat.format(v, "d")
    assert calls and out == "99"
    both_format(v, "d")


def test_custom_tzinfo_falls_back():
    class Weird(dt.tzinfo):
        def utcoffset(self, d):
            return None  # "aware" object that is_naive() calls naive

        def dst(self, d):
            return None

    v = dt.datetime(2026, 3, 8, 7, 30, tzinfo=Weird())
    with count_stock_dateformat() as calls:
        dateformat.format(v, "Y")
    assert calls
    both_format(v, "Y-m-d e O")

    class Raising(dt.tzinfo):
        def utcoffset(self, d):
            raise RuntimeError("no")

    assert both_format(dt.datetime(2026, 3, 8, tzinfo=Raising()), "Y")[0] == "raise"


def test_bad_default_timezone_raises_like_stock(monkeypatch):
    def boom():
        raise zoneinfo.ZoneInfoNotFoundError("nope")

    monkeypatch.setattr(dateformat, "get_default_timezone", boom)
    out = both_format(dt.datetime(2026, 3, 8), "Y")
    assert out[0] == "raise"


# --- through the template engine and formats ------------------------------------

TEMPLATE = engines["django"].from_string(
    "{{ v|date }}|{{ v|date:'SHORT_DATE_FORMAT' }}|{{ v|date:'DATETIME_FORMAT' }}|"
    "{{ v|date:'Y-m-d H:i' }}|{{ v|date:fmt }}|{{ v|time }}|{{ v|time:'H:i e' }}|{{ v }}|"
    "{% load l10n %}{{ v|unlocalize }}|{% localize off %}{{ v }}{% endlocalize %}"
)


@pytest.mark.parametrize("lang", ["en", "de", "ja", "es-mx", "pt-br"])
@pytest.mark.parametrize("use_tz", [True, False])
def test_date_filter_in_templates(lang, use_tz):
    values = DATETIMES + DATES + TIMES + [None, "", "2026-03-08", 0, timezone.now()]
    with translation.override(lang), override_settings(USE_TZ=use_tz):
        for v in values:
            for fmt in ["jS F Y", "O", ALL_CHARS]:
                assert_same_as_stock(lambda v=v, fmt=fmt: TEMPLATE.render({"v": v, "fmt": fmt}))


def test_active_timezone():
    with timezone.override(KATHMANDU):
        for v in DATETIMES:
            assert_same_as_stock(lambda v=v: TEMPLATE.render({"v": v, "fmt": "c"}))


def test_format_settings_and_format_modules():
    with override_settings(DATE_FORMAT="\\D\\a\\y j", DATETIME_FORMAT="Y H:i:s.u"):
        for v in DATETIMES[:3] + DATES[:2]:
            assert_same_as_stock(lambda v=v: formats.date_format(v))
            assert_same_as_stock(lambda v=v: formats.localize(v))
            assert_same_as_stock(lambda v=v: formats.date_format(v, "SHORT_DATETIME_FORMAT"))
    formats.reset_format_cache()


def test_uninstall_restores():
    from helpers import stock

    with stock():
        assert dateformat.format is dates.STOCK_FORMAT
        assert dateformat.time_format is dates.STOCK_TIME_FORMAT
    assert dateformat.format is dates.format
