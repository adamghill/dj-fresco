"""`Truncator.chars()`, which the `truncatechars` filter calls.

Stock counts characters one at a time, asking `unicodedata.combining()` about each, because a
combining character doesn't count towards the length. ASCII has none, so for ASCII text the
count is `len()` and the cut is a slice.

Only `_text_chars()` is replaced. Parsing the length, normalising the text and the HTML version
are stock's, and so are the two functions that work out the suffix ("…", its translation, or the
caller's own): they are called as often as stock calls them, so a bad suffix raises the same.
"""

from django.utils import text as django_text
from django.utils.safestring import SafeString

_ON: bool = False

STOCK_TEXT_CHARS = django_text.Truncator._text_chars


def _text_chars(self, length, truncate, text):
    t = type(text)
    # Python 3.13 and older: normalising an ASCII SafeString returns the SafeString itself.
    if (
        _ON
        and (t is str or t is SafeString)
        and text.isascii()
        and type(length) is int
        and length > 0
    ):
        keep = django_text.calculate_truncate_chars_length(length, truncate)
        if len(text) <= length:
            return text
        return django_text.add_truncation_text(text[:keep], truncate)
    return STOCK_TEXT_CHARS(self, length, truncate, text)


def install(patches):
    global _ON
    patches.set(django_text.Truncator, "_text_chars", _text_chars)
    _ON = True
