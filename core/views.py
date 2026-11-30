from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET, require_POST

from .downloads import (
    build_file_response, can_access_download, cleanup_expired_downloads, delete_stored_file,
)
from .models import DownloadHistory


def _visible_downloads_qs(user):
    qs = DownloadHistory.objects.select_related("user")
    if user.is_admin_role:
        return qs
    return qs.filter(user=user, requires_admin=False)


def _serialize_item(item, *, include_user=False):
    expired = item.is_expired
    can_redownload = item.status == DownloadHistory.Status.COMPLETED and not expired and bool(item.file_path)
    data = {
        "id": item.pk,
        "token": item.token,
        "file_name": item.file_name,
        "file_type": item.file_type,
        "file_type_label": item.get_file_type_display(),
        "file_size": item.file_size,
        "size_display": item.size_display,
        "status": item.status,
        "status_label": "Expired" if (item.status == DownloadHistory.Status.COMPLETED and expired) else item.get_status_display(),
        "progress": item.progress,
        "error_message": item.error_message,
        "created_at": timezone.localtime(item.created_at).strftime("%d-%m-%Y %I:%M %p"),
        "created_iso": item.created_at.isoformat(),
        "expired": expired,
        "can_download": can_redownload,
        "download_url": reverse("core:download_file", args=[item.token]) if can_redownload else "",
    }
    if include_user:
        data["user_name"] = item.user.get_full_name() or item.user.username
    return data


@login_required
def download_recent(request):
    cleanup_expired_downloads(limit=15)
    qs = _visible_downloads_qs(request.user)
    items = [_serialize_item(item, include_user=request.user.is_admin_role) for item in qs[:8]]
    processing_count = qs.filter(status=DownloadHistory.Status.PROCESSING).count()
    return JsonResponse({
        "items": items,
        "processing_count": processing_count,
        "total_count": qs.count(),
    })


@login_required
def download_list(request):
    cleanup_expired_downloads(limit=25)
    qs = _visible_downloads_qs(request.user)
    status = request.GET.get("status", "")
    ftype = request.GET.get("type", "")
    if status in DownloadHistory.Status.values:
        qs = qs.filter(status=status)
    else:
        status = ""
    if ftype in DownloadHistory.FileType.values:
        qs = qs.filter(file_type=ftype)
    else:
        ftype = ""

    paginator = Paginator(qs, 25)
    page = paginator.get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)

    return render(request, "core/downloads.html", {
        "page": page,
        "total": paginator.count,
        "status_filter": status,
        "type_filter": ftype,
        "statuses": DownloadHistory.Status.choices,
        "file_types": DownloadHistory.FileType.choices,
        "querystring": params.urlencode(),
        "is_admin": request.user.is_admin_role,
    })


@login_required
def download_file(request, token):
    record = get_object_or_404(DownloadHistory, token=token)
    if not can_access_download(request.user, record):
        raise PermissionDenied

    if record.status != DownloadHistory.Status.COMPLETED:
        messages.error(request, f'"{record.file_name}" is not available for download.')
        return redirect("core:download_list")

    if record.is_expired:
        delete_stored_file(record.file_path)
        record.delete()
        messages.warning(request, f'"{record.file_name}" has expired and was removed. Generate it again.')
        return redirect("core:download_list")

    response = build_file_response(record)
    if response is None:
        raise Http404("Download file is no longer available on disk.")
    return response


@login_required
@require_POST
def download_clear(request):
    qs = _visible_downloads_qs(request.user).exclude(status=DownloadHistory.Status.PROCESSING)
    for file_path in qs.values_list("file_path", flat=True):
        delete_stored_file(file_path)
    deleted_count, _ = qs.delete()

    wants_json = "application/json" in request.headers.get("Accept", "") or request.headers.get("X-Requested-With") == "XMLHttpRequest"
    if wants_json:
        return JsonResponse({"ok": True, "cleared": deleted_count})

    if deleted_count:
        messages.success(request, f"Cleared {deleted_count} download history item(s).")
    else:
        messages.info(request, "No completed or failed downloads to clear.")
    return redirect("core:download_list")


@require_GET
@cache_control(public=True, max_age=3600)
def pwa_manifest(request):
    icon_192 = static("pwa/icon-192.png")
    icon_512 = static("pwa/icon-512.png")
    icon_maskable = static("pwa/icon-maskable-512.png")
    payload = {
        "id": "/",
        "name": "Artyflakes POS",
        "short_name": "Artyflakes",
        "description": "Artyflakes Point of Sale and Inventory Management",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "display_override": ["standalone", "minimal-ui"],
        "orientation": "any",
        "background_color": "#FFF9F7",
        "theme_color": "#504041",
        "icons": [
            {
                "src": icon_192,
                "sizes": "192x192",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": icon_512,
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "any",
            },
            {
                "src": icon_maskable,
                "sizes": "512x512",
                "type": "image/png",
                "purpose": "maskable",
            },
        ],
        "shortcuts": [
            {
                "name": "POS Billing",
                "short_name": "POS",
                "url": reverse("pos:screen"),
                "icons": [{"src": icon_192, "sizes": "192x192", "type": "image/png"}],
            },
            {
                "name": "Sales List",
                "short_name": "Sales",
                "url": reverse("pos:sale_list"),
                "icons": [{"src": icon_192, "sizes": "192x192", "type": "image/png"}],
            },
            {
                "name": "Products",
                "short_name": "Products",
                "url": reverse("inventory:product_list"),
                "icons": [{"src": icon_192, "sizes": "192x192", "type": "image/png"}],
            },
            {
                "name": "Dashboard",
                "short_name": "Dashboard",
                "url": reverse("dashboard:home"),
                "icons": [{"src": icon_192, "sizes": "192x192", "type": "image/png"}],
            },
        ],
    }
    return JsonResponse(payload, content_type="application/manifest+json; charset=utf-8")


@require_GET
@cache_control(no_cache=True, no_store=True, must_revalidate=True)
def pwa_service_worker(request):
    response = render(
        request,
        "pwa/sw.js",
        {
            "pwa_version": settings.PWA_VERSION,
            "offline_url": reverse("pwa_offline"),
            "static_assets": {
                "icon_192": static("pwa/icon-192.png"),
                "icon_512": static("pwa/icon-512.png"),
                "apple_icon": static("pwa/apple-touch-icon.png"),
                "app_css": static("css/app.css"),
                "pos_css": static("css/pos.css"),
                "desktop_css": static("css/desktop-buttons.css"),
                "app_js": static("js/app.js"),
                "downloads_js": static("js/downloads.js"),
                "pwa_js": static("js/pwa.js"),
            },
        },
        content_type="application/javascript; charset=utf-8",
    )
    response["Service-Worker-Allowed"] = "/"
    return response


@require_GET
@cache_control(public=True, max_age=300)
def pwa_offline(request):
    return render(request, "pwa/offline.html")
