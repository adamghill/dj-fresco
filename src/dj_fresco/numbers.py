"""Number localisation: `formats.number_format` and `numberformat.format`.

`number_format()` costs three `get_format()` calls per number; once Django has
cached the three separators for the active language, the replacement reads
them straight from Django's own `formats._format_cache` (the same dict lookup
`get_format()` ends in). A missing entry goes to stock, which fills the cache.

`numberformat.format()` is replaced for an exact `Decimal`, `float` or `int`:
step for step the stock algorithm, with the per-call `Decimal("0.0..1")` cutoff
hoisted into a cache, and digits grouped by slicing instead of one at a time.
Huge exponents, non-finite values and every other input go to stock.

`number_format` re-checks that `get_format` is still the stock one (tests mock
it) and looks `numberformat.format` up at call time, as stock does.
"""

import threading
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.utils import formats, numberformat
from django.utils.safestring import mark_safe

_ON: bool = False

STOCK_NUMBER_FORMAT = formats.number_format
STOCK_GET_FORMAT = formats.get_format
STOCK_NF_FORMAT = numberformat.format

_CUTOFFS = {}
_lock = threading.Lock()


def install(patches):
    global _ON
    import sys

    # Modules that bound number_format by name. One imported after install()
    # binds ours, which behaves as stock once uninstalled (_ON is False).
    owners = [formats]
    humanize = sys.modules.get("django.contrib.humanize.templatetags.humanize")
    if humanize is not None:
        owners.append(humanize)
    patches.replace_everywhere(STOCK_NUMBER_FORMAT, number_format, owners)
    patches.replace_everywhere(STOCK_NF_FORMAT, format, [numberformat])
    _ON = True


def number_format(value, decimal_pos=None, use_l10n=None, force_grouping=False):
    """django.utils.formats.number_format"""
    if not _ON or formats.get_format is not STOCK_GET_FORMAT:
        return STOCK_NUMBER_FORMAT(value, decimal_pos, use_l10n, force_grouping)
    if use_l10n is None:
        use_l10n = True
    elif use_l10n is not True and use_l10n is not False:
        return STOCK_NUMBER_FORMAT(value, decimal_pos, use_l10n, force_grouping)
    lang = formats.get_language() if use_l10n else None
    if use_l10n and lang is None:
        # get_format() would call get_language() again; let stock do it.
        return STOCK_NUMBER_FORMAT(value, decimal_pos, use_l10n, force_grouping)
    cache = formats._format_cache  # rebound by reset_format_cache(): read it every call
    try:
        decimal_sep = cache["DECIMAL_SEPARATOR", lang]
        grouping = cache["NUMBER_GROUPING", lang]
        thousand_sep = cache["THOUSAND_SEPARATOR", lang]
    except KeyError:
        return STOCK_NUMBER_FORMAT(value, decimal_pos, use_l10n, force_grouping)
    return numberformat.format(
        value,
        decimal_sep,
        decimal_pos,
        grouping,
        thousand_sep,
        force_grouping=force_grouping,
        use_l10n=use_l10n,
    )


def _cutoff(decimal_pos):
    c = _CUTOFFS.get(decimal_pos)
    if c is None:
        c = Decimal("0." + "1".rjust(decimal_pos, "0"))
        with _lock:
            _CUTOFFS[decimal_pos] = c
    return c


def _can_group(grouping, thousand_sep):
    t = type(grouping)
    return type(thousand_sep) is str and (
        t is int or (t is tuple and grouping != () and all(type(size) is int for size in grouping))
    )


def _group(digits: str, grouping: Any, sep: str) -> str:
    """Group from the right. A tuple gives each group's size, e.g. (3, 2, 0): after the last
    size, or at a 0, the previous size repeats. A size that isn't positive ends the grouping."""
    sizes: Any = list(grouping[::-1]) if type(grouping) is tuple else [grouping]
    size: Any = sizes.pop()
    parts = []
    end = len(digits)
    while end > size > 0:
        parts.append(digits[end - size : end])
        end -= size
        if sizes:
            size = sizes.pop() or size
    if not parts:
        return digits
    parts.append(digits[:end])
    return sep.join(parts[::-1])


def format(  # noqa: A001 - replaces django.utils.numberformat.format
    number,
    decimal_sep,
    decimal_pos=None,
    grouping=0,
    thousand_sep="",
    force_grouping=False,
    use_l10n=None,
):
    """django.utils.numberformat.format"""
    t = type(number)
    if not _ON or not (t is Decimal or t is float or t is int):
        return STOCK_NF_FORMAT(
            number, decimal_sep, decimal_pos, grouping, thousand_sep, force_grouping, use_l10n
        )
    use = True if use_l10n is None else use_l10n
    use_grouping = use and settings.USE_THOUSAND_SEPARATOR
    use_grouping = use_grouping or force_grouping
    use_grouping = use_grouping and grouping != 0
    if (use_grouping and not _can_group(grouping, thousand_sep)) or not (
        decimal_pos is None or (type(decimal_pos) is int and 0 <= decimal_pos <= 64)
    ):
        return STOCK_NF_FORMAT(
            number, decimal_sep, decimal_pos, grouping, thousand_sep, force_grouping, use_l10n
        )
    if t is int:
        if not decimal_pos and not use_grouping:
            return mark_safe(number)  # noqa: S308 - stock numberformat.format does the same
        str_number = str(number)
    elif t is float:
        str_number = str(number)
        if "e" in str_number.lower():
            # Stock goes through Decimal(str(number)); let it.
            return STOCK_NF_FORMAT(
                number, decimal_sep, decimal_pos, grouping, thousand_sep, force_grouping, use_l10n
            )
    else:
        if not number.is_finite():
            # Stock compares against the cutoff first (which raises for NaN when
            # decimal_pos is set) or returns str(number): either way, stock.
            return STOCK_NF_FORMAT(
                number, decimal_sep, decimal_pos, grouping, thousand_sep, force_grouping, use_l10n
            )
        if decimal_pos is not None and abs(number) < _cutoff(decimal_pos):
            number = Decimal("0")
        _, digits, exponent = number.as_tuple()
        if abs(exponent) + len(digits) > 200:  # ty: ignore[invalid-argument-type] - finite, so an int
            return STOCK_NF_FORMAT(
                number, decimal_sep, decimal_pos, grouping, thousand_sep, force_grouping, use_l10n
            )
        str_number = f"{number:f}"
    sign = ""
    if str_number[0] == "-":
        sign = "-"
        str_number = str_number[1:]
    if "." in str_number:
        int_part, dec_part = str_number.split(".")
        if decimal_pos is not None:
            dec_part = dec_part[:decimal_pos]
    else:
        int_part, dec_part = str_number, ""
    if decimal_pos is not None:
        dec_part += "0" * (decimal_pos - len(dec_part))
    dec_part = dec_part and decimal_sep + dec_part
    if use_grouping:
        int_part = _group(int_part, grouping, thousand_sep)
    return sign + int_part + dec_part


def clear():
    with _lock:
        _CUTOFFS.clear()


def cache_size():
    return len(_CUTOFFS)
