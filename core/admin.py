from django.contrib import admin

from .models import DownloadHistory


@admin.register(DownloadHistory)
class DownloadHistoryAdmin(admin.ModelAdmin):
    list_display = ("file_name", "file_type", "status", "user", "file_size", "requires_admin", "created_at", "expires_at")
    list_filter = ("status", "file_type", "requires_admin")
    search_fields = ("file_name", "user__username")
    readonly_fields = ("token", "file_path", "file_size", "created_at", "updated_at")
