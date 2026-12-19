"""A builtins library that shadows `stringformat` (the widget fast path must notice)."""

from django import template

register = template.Library()


@register.filter(is_safe=True)
def stringformat(value, arg):
    return str(value).upper() + "!"
