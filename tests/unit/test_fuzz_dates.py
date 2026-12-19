"""Differential fuzz: random format strings x values x zones x languages."""

import datetime as dt
import zoneinfo

from django.test.utils import override_settings
from django.utils import dateformat, translation
from helpers import examples, outcome, stock
from hypothesis import given, settings
from hypothesis import strategies as st

FORMAT_ALPHABET = list("aAbcdDeEfFgGhHiIjlLmMnNoOPrsStTUuwWyYzZ") + list("\\\\%- :/.,xq{}'\"")
fmts = st.text(alphabet=st.sampled_from(FORMAT_ALPHABET), max_size=14)
zones = st.sampled_from(
    [
        None,
        dt.UTC,
        dt.timezone(dt.timedelta(hours=5, minutes=45)),
        zoneinfo.ZoneInfo("America/Chicago"),
        zoneinfo.ZoneInfo("Europe/London"),
        zoneinfo.ZoneInfo("Australia/Lord_Howe"),  # 30-minute DST shift
    ]
)
values = st.one_of(
    st.builds(lambda d, z: d.replace(tzinfo=z), st.datetimes(), zones),
    st.dates(),
    st.times(),
)


@settings(max_examples=examples(600), deadline=None)
@given(
    value=values,
    fmt=fmts,
    lang=st.sampled_from(["en", "de", "fr", "ja", "ru", "es-mx"]),
    tz=st.sampled_from(["UTC", "America/Chicago", "Asia/Kathmandu"]),
    use_tz=st.booleans(),
)
def test_dateformat_matches_stock(value, fmt, lang, tz, use_tz):
    def run():
        return (
            outcome(lambda: dateformat.format(value, fmt)),
            outcome(lambda: dateformat.time_format(value, fmt)),
        )

    with translation.override(lang), override_settings(TIME_ZONE=tz, USE_TZ=use_tz):
        fast = run()
        with stock():
            slow = run()
    assert fast == slow
