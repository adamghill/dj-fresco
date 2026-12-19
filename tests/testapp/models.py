from django.db import models
from django.utils.safestring import mark_safe
from django.utils.translation import gettext_lazy as _


class Category(models.Model):
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Item(models.Model):
    name = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    created = models.DateTimeField()
    category = models.ForeignKey(Category, on_delete=models.CASCADE)

    def __str__(self):
        return self.name


class Tag(models.Model):
    name = models.CharField(max_length=50)

    def __str__(self):
        return self.name


class Gadget(models.Model):
    """One field per widget the fast paths cover (and some they don't)."""

    class Size(models.IntegerChoices):
        SMALL = 1, _("Small")
        LARGE = 2, _("Large <&>")

    STATUS = [
        ("", "---"),
        (_("Live"), [("on", _("On")), ("paused", "Paused <b>")]),
        ("Gone", [("off", "Off"), ("dead", mark_safe("Dead <i>safe</i>"))]),
    ]

    name = models.CharField(_("name"), max_length=100)
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, blank=True)
    size = models.IntegerField(choices=Size.choices, default=Size.SMALL)
    released = models.DateField(null=True, blank=True)
    opens = models.TimeField(null=True, blank=True)
    created = models.DateTimeField()
    active = models.BooleanField(null=True)
    category = models.ForeignKey(Category, on_delete=models.CASCADE)
    tags = models.ManyToManyField(Tag, blank=True)

    def __str__(self):
        return self.name


class Part(models.Model):
    gadget = models.ForeignKey(Gadget, on_delete=models.CASCADE)
    label = models.CharField(max_length=50)
    note = models.TextField(blank=True)
    qty = models.PositiveIntegerField(default=1)
