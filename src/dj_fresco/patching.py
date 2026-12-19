"""In-place patches that `uninstall()` can undo exactly.

Every patch replaces one attribute on a module or class and remembers what was
there (including "nothing": a class attribute that was inherited is deleted
again on restore, so the MRO is back to what it was). Classes are patched in
place, never replaced, so `isinstance` and class identity are unaffected.
"""

import contextlib
import threading

_MISSING = object()


class Patches:
    def __init__(self):
        self._applied = []  # (owner, name, previous raw value or _MISSING)
        self.lock = threading.RLock()

    def set(self, owner, name, value):
        previous = owner.__dict__.get(name, _MISSING)
        setattr(owner, name, value)
        self._applied.append((owner, name, previous))

    def replace_everywhere(self, original, replacement, owners):
        """Rebind every `owner.<name> is original` to `replacement`.

        Django binds some helpers by name at import (`from django.utils.formats
        import localize` in template/base.py), so patching the defining module
        alone would miss those call sites.
        """
        for owner in owners:
            for name, value in list(owner.__dict__.items()):
                if value is original:
                    self.set(owner, name, replacement)

    def restore(self):
        while self._applied:
            owner, name, previous = self._applied.pop()
            if previous is _MISSING:
                with contextlib.suppress(AttributeError):
                    delattr(owner, name)
            else:
                setattr(owner, name, previous)

    def __bool__(self):
        return bool(self._applied)

    def describe(self):
        return [f"{getattr(owner, '__name__', owner)}.{name}" for owner, name, _ in self._applied]
