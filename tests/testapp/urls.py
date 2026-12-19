from django.contrib import admin
from django.shortcuts import render
from django.urls import path

from testapp.models import Item


def items(request):
    return render(request, "testapp/items.html", {"items": list(Item.objects.order_by("id")[:50])})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("items/", items),
]
