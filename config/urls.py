"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
"""
import os

from django.contrib import admin
from django.conf import settings
from django.urls import include, path, re_path
from django.views.static import serve

from core import views as core_views

urlpatterns = [
    path("manifest.webmanifest", core_views.pwa_manifest, name="pwa_manifest"),
    path("sw.js", core_views.pwa_service_worker, name="pwa_sw"),
    path("offline/", core_views.pwa_offline, name="pwa_offline"),
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("dashbord/", include("dashboard.urls")),
    path("", include("pos.urls")),
    path("inventory/", include("inventory.urls")),
    path("purchase/", include("purchase.urls")),
    path("expenses/", include("expenses.urls")),
    path("reports/", include("reports.urls")),
    path("people/", include("people.urls")),
    path("settings/", include("storeconfig.urls")),
    path("promotions/", include("promotions.urls")),
    path("woo/", include("woosync.urls")),
    path("downloads/", include("core.urls")),
]

SERVE_MEDIA = os.getenv("DJANGO_SERVE_MEDIA", "1").strip().lower() in ("1", "true", "yes")
if settings.DEBUG or SERVE_MEDIA:
    urlpatterns += [
        re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT}),
    ]