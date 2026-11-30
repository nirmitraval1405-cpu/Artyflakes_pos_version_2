import csv
import io
import logging
import os
import re
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.http import FileResponse
from django.utils import timezone

from .models import DownloadHistory

log = logging.getLogger(__name__)
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def get_download_root():
    root = Path(getattr(settings, "PRIVATE_DOWNLOAD_ROOT", Path(settings.BASE_DIR) / "private_downloads"))
    root.mkdir(parents=True, exist_ok=True)
    return root


def sanitize_filename(name, default="download.bin"):
    base = os.path.basename(str(name or "").strip())
    clean = SAFE_NAME_RE.sub("_", base).strip("._")
    return (clean or default)[:180]


def infer_file_type(file_name, content_type=""):
    lower = (file_name or "").lower()
    ctype = (content_type or "").lower()
    if lower.endswith(".pdf") or "pdf" in ctype:
        return DownloadHistory.FileType.PDF
    if lower.endswith((".xlsx", ".xls")) or "spreadsheet" in ctype or "excel" in ctype:
        return DownloadHistory.FileType.EXCEL
    if lower.endswith(".csv") or "csv" in ctype:
        return DownloadHistory.FileType.CSV
    if lower.endswith(".zip") or "zip" in ctype:
        return DownloadHistory.FileType.ZIP
    return DownloadHistory.FileType.OTHER


def resolve_private_path(rel_path):
    if not rel_path:
        return None
    root = get_download_root().resolve()
    candidate = (root / rel_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def delete_stored_file(rel_path):
    full = resolve_private_path(rel_path)
    if full is None:
        return False
    try:
        if full.is_file():
            full.unlink()
            return True
    except OSError:
        log.warning("Could not delete download file %s", rel_path, exc_info=True)
    return False


def cleanup_expired_downloads(limit=50):
    """Remove expired DownloadHistory records and delete their underlying private files."""
    now = timezone.now()
    expired = list(
        DownloadHistory.objects.filter(expires_at__isnull=False, expires_at__lte=now).order_by("expires_at")[:limit]
    )
    if not expired:
        return 0
    ids = []
    for item in expired:
        delete_stored_file(item.file_path)
        ids.append(item.pk)
    deleted_count, _ = DownloadHistory.objects.filter(pk__in=ids).delete()
    return deleted_count


def can_access_download(user, record):
    if not user or not user.is_authenticated:
        return False
    if user.is_admin_role:
        return True
    return record.user_id == user.pk and not record.requires_admin


def _expiry_dt():
    hours = max(1, int(getattr(settings, "DOWNLOAD_EXPIRY_HOURS", 168)))
    return timezone.now() + timedelta(hours=hours)


def _new_rel_path(safe_name):
    now = timezone.localtime()
    return f"{now:%Y}/{now:%m}/{uuid.uuid4().hex}_{safe_name}"


def record_failed_download(
    request, *, file_name, file_type=None, content_type="", error_message="Export failed.",
    requires_admin=False, source_url=""
):
    safe_name = sanitize_filename(file_name)
    ftype = file_type or infer_file_type(safe_name, content_type)
    return DownloadHistory.objects.create(
        user=request.user,
        file_name=safe_name,
        file_type=ftype,
        content_type=content_type or "application/octet-stream",
        requires_admin=requires_admin,
        source_url=(source_url or request.get_full_path())[:500],
        status=DownloadHistory.Status.FAILED,
        progress=0,
        error_message=str(error_message or "Export failed.")[:255],
        expires_at=_expiry_dt(),
    )


def build_file_response(record):
    full_path = resolve_private_path(record.file_path)
    if full_path is None or not full_path.is_file():
        return None
    fh = open(full_path, "rb")
    response = FileResponse(fh, as_attachment=True, filename=record.file_name, content_type=record.content_type)
    response["Content-Length"] = str(full_path.stat().st_size)
    response["X-Content-Type-Options"] = "nosniff"
    return response


def serve_recorded_download(
    request,
    *,
    file_name,
    content_type,
    producer,
    file_type=None,
    requires_admin=False,
    source_url="",
):
    """
    Create a Processing DownloadHistory entry, stream/write output from `producer(fh, set_progress)`
    to a private file outside MEDIA_ROOT, mark Completed (or Failed on error), and stream it back
    with Content-Disposition: attachment.
    """
    if requires_admin and not request.user.is_admin_role:
        raise PermissionDenied

    cleanup_expired_downloads(limit=25)

    safe_name = sanitize_filename(file_name)
    ftype = file_type or infer_file_type(safe_name, content_type)
    rel_path = _new_rel_path(safe_name)
    full_path = resolve_private_path(rel_path)
    full_path.parent.mkdir(parents=True, exist_ok=True)

    record = DownloadHistory.objects.create(
        user=request.user,
        file_name=safe_name,
        file_type=ftype,
        content_type=content_type,
        file_path=rel_path,
        source_url=(source_url or request.get_full_path())[:500],
        requires_admin=requires_admin,
        status=DownloadHistory.Status.PROCESSING,
        progress=0,
        expires_at=_expiry_dt(),
    )

    last_progress = 0

    def set_progress(pct):
        nonlocal last_progress
        val = max(0, min(99, int(pct)))
        if val - last_progress >= 10:
            last_progress = val
            DownloadHistory.objects.filter(pk=record.pk).update(progress=val)

    try:
        with open(full_path, "wb") as fh:
            result = producer(fh, set_progress)
            if isinstance(result, (bytes, bytearray)):
                fh.write(result)
            elif isinstance(result, str):
                fh.write(result.encode("utf-8"))
        size = full_path.stat().st_size
        record.file_size = size
        record.status = DownloadHistory.Status.COMPLETED
        record.progress = 100
        record.save(update_fields=["file_size", "status", "progress", "updated_at"])
    except Exception as exc:
        delete_stored_file(rel_path)
        record.file_path = ""
        record.file_size = 0
        record.status = DownloadHistory.Status.FAILED
        record.error_message = str(exc)[:255]
        record.save(update_fields=["file_path", "file_size", "status", "error_message", "updated_at"])
        raise

    return build_file_response(record)


def write_csv_to_file(fh, headers, rows_iter, *, total_count=None, progress_cb=None, trailing_rows=None):
    """Stream CSV rows directly to a binary file handle without buffering the whole file in memory."""
    wrapper = io.TextIOWrapper(fh, encoding="utf-8", newline="")
    try:
        writer = csv.writer(wrapper)
        writer.writerow(headers)
        for idx, row in enumerate(rows_iter, start=1):
            writer.writerow(row)
            if progress_cb and total_count and idx % 200 == 0:
                progress_cb(min(95, int((idx * 95) / total_count)))
        if trailing_rows:
            for row in trailing_rows:
                writer.writerow(row)
        wrapper.flush()
    finally:
        wrapper.detach()
