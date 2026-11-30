from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("", views.download_list, name="download_list"),
    path("api/recent/", views.download_recent, name="download_recent"),
    path("file/<str:token>/", views.download_file, name="download_file"),
    path("clear/", views.download_clear, name="download_clear"),
]
