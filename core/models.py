import secrets

from django.conf import settings
from django.db import models
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


def _default_download_token():
    return secrets.token_urlsafe(24)


class DownloadHistory(TimeStampedModel):
    """Tracks generated reports, PDFs, and exports stored privately outside MEDIA_ROOT."""

    class FileType(models.TextChoices):
        PDF = "pdf", "PDF"
        EXCEL = "excel", "Excel"
        CSV = "csv", "CSV"
        ZIP = "zip", "ZIP"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PROCESSING = "processing", "Processing"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="download_history",
    )
    token = models.CharField(max_length=64, unique=True, default=_default_download_token)
    file_name = models.CharField(max_length=255)
    file_type = models.CharField(max_length=12, choices=FileType.choices, default=FileType.OTHER)
    content_type = models.CharField(max_length=120, default="application/octet-stream")
    file_size = models.BigIntegerField(default=0)
    file_path = models.CharField(max_length=500, blank=True)
    source_url = models.CharField(max_length=500, blank=True)
    requires_admin = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PROCESSING)
    progress = models.PositiveSmallIntegerField(default=0)
    error_message = models.CharField(max_length=255, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["user", "created_at"]),
            models.Index(fields=["expires_at"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self):
        return f"{self.file_name} ({self.get_status_display()})"

    @property
    def is_expired(self):
        return bool(self.expires_at and self.expires_at <= timezone.now())

    @property
    def size_display(self):
        size = int(self.file_size or 0)
        if size <= 0:
            return "—"
        if size < 1024:
            return f"{size} B"
        if size < 1024 * 1024:
            return f"{size / 1024:.1f} KB"
        return f"{size / (1024 * 1024):.2f} MB"
