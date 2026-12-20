"""HTML escaping: `escape`, `conditional_escape` and `mark_safe`.

Stock wraps `escape()` and `mark_safe()` in `keep_lazy`, which walks the arguments in a
generator to look for lazy strings, on every call. A 100-row admin changelist makes
thousands of those calls. The replacements test the argument's exact type first, so a plain
`str` or a `SafeString` skips the wrapper. The escaping itself is still `html.escape()`.

Every other type is finished here too, because calling stock after these checks would be slower
than stock alone. Lazy strings are found with stock's own test. `escape()` and `mark_safe()` then
call the function inside Django's `keep_lazy` wrapper, and `conditional_escape()` follows stock's
steps.

`format_html()` isn't replaced: it calls these through `django.utils.html`, which is where
its time went. `conditional_escape()` looks `escape` up there at call time, as stock does,
so a project (or a test) that replaces `escape` still gets its own.
"""

import functools
import html
import sys
from typing import Any

from django.utils import html as django_html
from django.utils import safestring
from django.utils.functional import Promise, lazy
from django.utils.safestring import SafeString

_ON: bool = False

STOCK_ESCAPE = django_html.escape
STOCK_CONDITIONAL_ESCAPE = django_html.conditional_escape
STOCK_MARK_SAFE = safestring.mark_safe

# Django's functions without their keep_lazy wrapper, and what the wrapper calls for a lazy string.
_ESCAPE = STOCK_ESCAPE.__wrapped__
_MARK_SAFE = STOCK_MARK_SAFE.__wrapped__
_LAZY_ESCAPE = lazy(_ESCAPE, SafeString)
_LAZY_MARK_SAFE = lazy(_MARK_SAFE, SafeString)


# update_wrapper: pickle and the migration writer refer to a function by module and name,
# which must stay Django's.
def _as(stock):
    return lambda fn: functools.update_wrapper(fn, stock)


@_as(STOCK_ESCAPE)
def escape(text):
    if _ON:
        t = type(text)
        if t is str or t is SafeString:
            return SafeString(html.escape(text))
        if isinstance(text, Promise):
            return _LAZY_ESCAPE(text)
        return _ESCAPE(text)
    return STOCK_ESCAPE(text)


@_as(STOCK_CONDITIONAL_ESCAPE)
def conditional_escape(text: Any):
    if _ON:
        t = type(text)
        if t is SafeString:
            return text.__html__()
        if t is str:
            return django_html.escape(text)
        if isinstance(text, Promise):
            text = str(text)
        if hasattr(text, "__html__"):
            return text.__html__()  # ty: ignore[not-callable]
        return django_html.escape(text)
    return STOCK_CONDITIONAL_ESCAPE(text)


@_as(STOCK_MARK_SAFE)
def mark_safe(s):
    if _ON:
        t = type(s)
        if t is SafeString:
            return s
        if t is str:
            return SafeString(s)
        if isinstance(s, Promise):
            return _LAZY_MARK_SAFE(s)
        return _MARK_SAFE(s)
    return STOCK_MARK_SAFE(s)


REPLACEMENTS = (
    (STOCK_ESCAPE, escape),
    (STOCK_CONDITIONAL_ESCAPE, conditional_escape),
    (STOCK_MARK_SAFE, mark_safe),
)


def install(patches):
    """Django's modules bind these by name, so rebind them in every Django module loaded so
    far. One imported later binds the replacements itself."""
    global _ON
    new_for = {id(stock): new for stock, new in REPLACEMENTS}
    for name, module in list(sys.modules.items()):
        if name.startswith("django.") and hasattr(module, "__dict__"):
            for attr, value in list(module.__dict__.items()):
                new = new_for.get(id(value))
                if new is not None:
                    patches.set(module, attr, new)
    _ON = True
