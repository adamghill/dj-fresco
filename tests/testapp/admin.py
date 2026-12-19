from django.contrib import admin

from testapp.models import Category, Gadget, Item, Part, Tag


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name"]


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ["name", "price", "created", "category"]
    list_filter = ["category"]
    search_fields = ["name"]
    list_per_page = 100


admin.site.register(Tag)


class PartInline(admin.TabularInline):
    model = Part
    extra = 2


@admin.register(Gadget)
class GadgetAdmin(admin.ModelAdmin):
    list_display = ["name", "status", "size", "category", "active"]
    list_editable = ["status", "size", "category", "active"]
    list_filter = ["status", "size", "active", "category"]
    filter_horizontal = ["tags"]
    radio_fields = {"size": admin.HORIZONTAL, "category": admin.VERTICAL}
    inlines = [PartInline]
