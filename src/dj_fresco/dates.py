"""Compiled date/time format strings for `django.utils.dateformat`.

Stock `DateFormat.format()` splits the format string with a regex on every
call, then does a `getattr` + method call + `str()` per format character, and
its constructor works out the timezone (and DST ambiguity) even when no
timezone character is used. Here each format string is compiled once into a
small function: one `%`-format over the value's fields.

Exactness rules (a value outside them goes to stock `format()`):

* the value's type is exactly `datetime.datetime`, `datetime.date` or (for
  `time_format`) `datetime.time` - subclasses may override any field;
* the format string is exactly `str` or `SafeString`; it is tokenised with
  Django's own `re_formatchars`/`re_escaped`, so escapes and literals match;
* no timezone character (`e I O T Z r`): those read the timezone the
  constructor computes, and stock owns that;
* a `date` with a time character raises TypeError in stock: stock does it;
* an aware datetime's tzinfo is exactly `datetime.timezone` or `ZoneInfo`
  (the constructor's `utcoffset()` calls cannot raise or return None); a naive
  one still calls `get_default_timezone()`, so a bad TIME_ZONE raises as stock;
* numeric characters are `%02d`-style fields, exactly the stock expression;
  every other character (month/day names, `P`, `c`, `U`, `W`, ...) calls the
  stock method on a bare `DateFormat` whose `timezone` is None, so
  translations and calendar maths are Django's own code.
"""

import datetime
import threading
import zoneinfo

from django.utils import dateformat
from django.utils.safestring import SafeString

_ON: bool = False

STOCK_FORMAT = dateformat.format
STOCK_TIME_FORMAT = dateformat.time_format
DateFormat = dateformat.DateFormat
TimeFormat = dateformat.TimeFormat

_TZ_CHARS = frozenset("eIOTZr")
_TZ_TYPES = (datetime.timezone, zoneinfo.ZoneInfo)

# char -> (% conversion, expression over `d`). Each is exactly the stock method:
# e.g. DateFormat.d is `"%02d" % self.data.day`, DateFormat.j is `self.data.day`
# passed through str() (== "%d" for an int).
_FIELDS = {
    "d": ("%02d", "d.day"),
    "j": ("%d", "d.day"),
    "m": ("%02d", "d.month"),
    "n": ("%d", "d.month"),
    "y": ("%02d", "d.year % 100"),
    "Y": ("%04d", "d.year"),
    "H": ("%02d", "d.hour"),
    "G": ("%d", "d.hour"),
    "h": ("%02d", "(d.hour % 12 or 12)"),
    "g": ("%d", "(d.hour % 12 or 12)"),
    "i": ("%02d", "d.minute"),
    "s": ("%02d", "d.second"),
    "u": ("%06d", "d.microsecond"),
    "w": ("%d", "((d.weekday() + 1) % 7)"),
}

_NO = object()  # cached "this format string is not compiled"
_PLANS = {}  # (kind, format string) -> (fn, date_ok) | _NO
_LIMIT = 1024
_lock = threading.Lock()


def compile_format(fmt, kind):
    """Compile fmt for kind "date" (DateFormat) or "time" (TimeFormat).

    Returns (fn, date_ok) or None when the format has to go to stock.
    """
    cls = DateFormat if kind == "date" else TimeFormat
    pieces = dateformat.re_formatchars.split(fmt)
    template = []
    args = []
    bare = False
    date_ok = True
    for i, piece in enumerate(pieces):
        if i % 2:
            if piece in _TZ_CHARS or not hasattr(cls, piece):
                return None
            if hasattr(TimeFormat, piece):
                date_ok = False
            field = _FIELDS.get(piece)
            if field is not None:
                template.append(field[0])
                args.append(field[1])
            else:
                template.append("%s")
                args.append(f"str(df.{piece}())")
                bare = True
        elif piece:
            template.append(dateformat.re_escaped.sub(r"\1", piece).replace("%", "%%"))
    body = []
    if bare:
        body.append("    df = _new(_cls)")
        body.append("    df.data = d")
        body.append("    df.timezone = None")
    text = "".join(template)
    if args:
        body.append(f"    return {text!r} % ({', '.join(args)},)")
    else:
        body.append(f"    return {text.replace('%%', '%')!r}")
    src = "def _fmt(d):\n" + "\n".join(body) + "\n"
    namespace = {"_new": object.__new__, "_cls": cls}
    # Safe: each format char is a DateFormat/TimeFormat method name; literal text goes in via repr().
    exec(compile(src, f"<dj_fresco format {fmt!r}>", "exec"), namespace)  # noqa: S102
    return namespace["_fmt"], date_ok


def _plan(fmt, kind):
    key = (kind, fmt)
    plan = _PLANS.get(key)
    if plan is None:
        plan = compile_format(str.__str__(fmt), kind) or _NO
        with _lock:
            if len(_PLANS) >= _LIMIT:
                for old in list(_PLANS)[: _LIMIT // 10]:
                    del _PLANS[old]
            _PLANS[key] = plan
    return plan


def _datetime_ok(value):
    tz = value.tzinfo
    if tz is None:
        # Stock DateFormat() calls this for every naive datetime.
        tz = dateformat.get_default_timezone()
    return type(tz) in _TZ_TYPES


def format(value, format_string):  # noqa: A001 - replaces django.utils.dateformat.format
    """django.utils.dateformat.format"""
    t = type(value)
    if (
        _ON
        and (t is datetime.datetime or t is datetime.date)
        and (type(format_string) is str or type(format_string) is SafeString)
    ):
        plan = _plan(format_string, "date")
        if plan is not _NO and (_datetime_ok(value) if t is datetime.datetime else plan[1]):
            return plan[0](value)
    return STOCK_FORMAT(value, format_string)


def time_format(value, format_string):
    """django.utils.dateformat.time_format"""
    t = type(value)
    if (
        _ON
        and (t is datetime.time or t is datetime.datetime)
        and (type(format_string) is str or type(format_string) is SafeString)
    ):
        plan = _plan(format_string, "time")
        if plan is not _NO and (t is datetime.time or _datetime_ok(value)):
            return plan[0](value)
    return STOCK_TIME_FORMAT(value, format_string)


def clear():
    with _lock:
        _PLANS.clear()


def cache_size():
    return len(_PLANS)
