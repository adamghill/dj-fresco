"""HTML escaping: `escape`, `conditional_escape` and `mark_safe`.

Stock wraps `escape()` and `mark_safe()` in `keep_lazy`, which walks the arguments in a
generator to look for lazy strings, on every call. A 100-row admin changelist makes
thousands of those calls. The replacements test the argument's exact type first, so a plain
`str` or a `SafeString` skips the wrapper. The escaping itself is still `html.escape()`.

Anything else goes to stock: lazy strings, `str` subclasses, objects with `__html__`,
numbers, `None` and callables (`mark_safe` as a decorator).

`format_html()` isn't replaced: it calls these through `django.utils.html`, which is where
its time went. `conditional_escape()` looks `escape` up there at call time, as stock does,
so a project (or a test) that replaces `escape` still gets its own.
"""

import functools
import html
import sys

from django.utils import html as django_html
from django.utils import safestring
from django.utils.safestring import SafeString

_ON: bool = False

STOCK_ESCAPE = django_html.escape
STOCK_CONDITIONAL_ESCAPE = django_html.conditional_escape
STOCK_MARK_SAFE = safestring.mark_safe


# update_wrapper: pickle and the migration writer refer to a function by module and name,
# which must stay Django's.
def _as(stock):
    return lambda fn: functools.update_wrapper(fn, stock)


@_as(STOCK_ESCAPE)
def escape(text):
    t = type(text)
    if _ON and (t is str or t is SafeString):
        return SafeString(html.escape(text))
    return STOCK_ESCAPE(text)


@_as(STOCK_CONDITIONAL_ESCAPE)
def conditional_escape(text):
    if _ON:
        t = type(text)
        if t is SafeString:
            return text.__html__()
        if t is str:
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
