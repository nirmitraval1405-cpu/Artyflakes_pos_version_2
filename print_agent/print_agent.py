"""Artyflakes POS — Custom Local Direct Print Agent for Windows.

Listens strictly on 127.0.0.1:9191 (never exposed to LAN/internet).
Uses:
  - Installed Google Chrome or Microsoft Edge (headless) to render HTML/CSS/SVG
    barcodes to exact physical millimeter PDF pages.
  - pypdfium2 + Pillow to rasterize PDF pages to crisp thermal-friendly bitmaps.
  - pywin32 (win32print / win32ui) to send pages directly to any selected
    Windows printer with ZERO print preview dialog and ZERO third-party apps.

Endpoints:
  GET  /health   -> agent status & printer count
  GET  /printers -> list of installed Windows printers & default printer
  POST /print    -> render & print HTML page(s) directly to the chosen printer
"""

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

import pypdfium2 as pdfium
from PIL import Image, ImageWin
import win32con
import win32gui
import win32print
import win32ui

AGENT_VERSION = "1.0.0"
HOST = os.getenv("PRINT_AGENT_HOST", "127.0.0.1").strip() or "127.0.0.1"
PORT = int(os.getenv("PRINT_AGENT_PORT", "9191"))
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_PAGES = 200
MAX_COPIES = 100
ALLOWED_DENSITIES = (150, 203, 300, 600)
ALLOWED_ORIENTATIONS = ("portrait", "landscape")

_DEFAULT_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:8080",
    "http://localhost:8080",
    "https://pos.hiteshartcraft.com",
    "https://www.pos.hiteshartcraft.com",
    "https://*.ngrok-free.app",
    "https://*.ngrok-free.dev",
]
_env_origins = [o.strip() for o in os.getenv("AGENT_ALLOWED_ORIGINS", "").split(",") if o.strip()]
ALLOWED_ORIGINS = _env_origins or _DEFAULT_ORIGINS

BROWSER_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
]

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("print_agent")

_print_lock = threading.Lock()


def find_browser():
    custom = os.getenv("PRINT_AGENT_BROWSER", "").strip()
    if custom and Path(custom).is_file():
        return custom
    for candidate in BROWSER_CANDIDATES:
        if Path(candidate).is_file():
            return candidate
    raise RuntimeError(
        "Neither Google Chrome nor Microsoft Edge was found to render HTML labels."
    )


_VIRTUAL_KEYWORDS = (
    "print to pdf", "xps document", "onenote", "send to onenote",
    "fax", "pdfcreator", "foxit", "adobe pdf", "cutepdf", "microsoft xps",
)
_VIRTUAL_PORTS = ("PORTPROMPT:", "FILE:", "NUL:", "SHRFAX:")
_LABEL_KEYWORDS = (
    "label", "hilabel", "barcode", "tsc", "zebra", "zdesigner", "godex",
    "xprinter", "argox", "datamax", "sato", "dymo", "brother ql", "ql-",
    "2inch", "2-inch", "4inch", "4x6", "rp4xx", "zd2", "zd4",
)
_RECEIPT_KEYWORDS = (
    "pos80", "pos-80", "pos58", "pos-58", "receipt", "epson tm", "tm-t",
    "tm-m", "star tsp", "rp80", "rp58", "bixolon srp", "58mm", "80mm", "72mm",
    "thermal", "esc/pos", "escpos",
)
_DUPLICATE_SUFFIX_RE = re.compile(r"(\(\s*\d+\s*\)|copy\s*\d+)\s*$", re.IGNORECASE)
_PRINTER_STATUS_OFFLINE = 0x00000080
_PRINTER_STATUS_ERROR = 0x00000002


def _is_duplicate_queue_name(name):
    return bool(_DUPLICATE_SUFFIX_RE.search(name.strip()))


def _classify_printer(name, driver, port, width_mm, height_mm):
    hay = f"{name} {driver}".lower()
    port_up = (port or "").strip().upper()
    is_virtual = (
        port_up in _VIRTUAL_PORTS
        or any(k in hay for k in _VIRTUAL_KEYWORDS)
    )
    if is_virtual:
        return True, ["virtual"]

    roles = []
    if any(k in hay for k in _LABEL_KEYWORDS):
        roles.append("label")
    if any(k in hay for k in _RECEIPT_KEYWORDS):
        roles.append("receipt")

    # Physical dimension heuristics when driver/name doesn't state the role explicitly.
    if width_mm > 0:
        if 10 <= width_mm <= 65 and height_mm <= 220 and "label" not in roles:
            roles.append("label")
        elif 45 <= width_mm <= 85 and height_mm >= 400 and "receipt" not in roles:
            roles.append("receipt")
        elif width_mm >= 140 and "document" not in roles:
            roles.append("document")

    if not roles:
        roles.append("document")
    return False, roles


def _pick_best_for_role(details, role, default_name):
    candidates = [
        d for d in details
        if (not d["is_virtual"]) and role in d["roles"]
    ]
    if not candidates:
        # For labels/receipts, fall back to a non-virtual default printer if nothing matched specifically.
        if role in ("label", "receipt") and default_name:
            for d in details:
                if d["name"] == default_name and not d["is_virtual"]:
                    return d["name"]
        return ""
    candidates.sort(key=lambda d: (
        0 if d["online"] else 1,
        1 if _is_duplicate_queue_name(d["name"]) else 0,
        0 if d["name"] == default_name else 1,
        d["name"].lower(),
    ))
    return candidates[0]["name"]


def _recommend_printers(details, default_name):
    return {
        "label": _pick_best_for_role(details, "label", default_name),
        "receipt": _pick_best_for_role(details, "receipt", default_name),
        "invoice": _pick_best_for_role(details, "document", default_name),
        "report": _pick_best_for_role(details, "document", default_name),
    }


def inspect_windows_printers(include_dc=True):
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    names = sorted({row[2] for row in win32print.EnumPrinters(flags) if row and row[2]})
    try:
        default_name = win32print.GetDefaultPrinter()
    except Exception:
        default_name = names[0] if names else ""

    details = []
    for name in names:
        driver = ""
        port = ""
        online = True
        status = 0
        dpi_x = 0
        dpi_y = 0
        width_mm = 0.0
        height_mm = 0.0
        h = None
        try:
            h = win32print.OpenPrinter(name)
            info = win32print.GetPrinter(h, 2)
            driver = str(info.get("pDriverName") or "")
            port = str(info.get("pPortName") or "")
            attrs = int(info.get("Attributes") or 0)
            status = int(info.get("Status") or 0)
            work_offline = bool(attrs & win32print.PRINTER_ATTRIBUTE_WORK_OFFLINE)
            status_offline = bool(status & (_PRINTER_STATUS_OFFLINE | _PRINTER_STATUS_ERROR))
            online = not (work_offline or status_offline)
            dm = info.get("pDevMode")
            if dm is not None:
                if getattr(dm, "PaperWidth", 0):
                    width_mm = round(dm.PaperWidth / 10.0, 1)
                if getattr(dm, "PaperLength", 0):
                    height_mm = round(dm.PaperLength / 10.0, 1)
        except Exception as exc:
            log.debug("Could not inspect metadata for printer '%s': %s", name, exc)
        finally:
            if h is not None:
                try:
                    win32print.ClosePrinter(h)
                except Exception:
                    pass

        if include_dc:
            dc = None
            try:
                dc = win32ui.CreateDC()
                dc.CreatePrinterDC(name)
                dpi_x = int(dc.GetDeviceCaps(win32con.LOGPIXELSX) or 0)
                dpi_y = int(dc.GetDeviceCaps(win32con.LOGPIXELSY) or 0)
                if dpi_x > 0:
                    width_mm = round(dc.GetDeviceCaps(win32con.HORZRES) / dpi_x * 25.4, 1)
                if dpi_y > 0:
                    height_mm = round(dc.GetDeviceCaps(win32con.VERTRES) / dpi_y * 25.4, 1)
            except Exception as exc:
                log.debug("Could not query DC caps for printer '%s': %s", name, exc)
            finally:
                if dc is not None:
                    try:
                        dc.DeleteDC()
                    except Exception:
                        pass

        is_virtual, roles = _classify_printer(name, driver, port, width_mm, height_mm)
        details.append({
            "name": name,
            "driver": driver,
            "port": port,
            "online": online,
            "status": status,
            "is_default": name == default_name,
            "is_virtual": is_virtual,
            "dpi_x": dpi_x,
            "dpi_y": dpi_y,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "roles": roles,
        })

    recommended = _recommend_printers(details, default_name)
    return names, default_name, details, recommended


def list_windows_printers():
    names, default_name, _, _ = inspect_windows_printers(include_dc=False)
    return names, default_name


def is_origin_allowed(origin):
    if not origin:
        return True  # Local CLI / health checks without Origin header
    parsed = urlparse(origin.strip())
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    norm = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    for entry in ALLOWED_ORIGINS:
        entry = entry.strip().lower().rstrip("/")
        if not entry:
            continue
        if norm == entry:
            return True
        if "*." in entry:
            ep = urlparse(entry)
            suffix = ep.netloc.lstrip("*")
            if parsed.scheme.lower() == ep.scheme and parsed.netloc.lower().endswith(suffix):
                return True
    return False


def clamp_float(value, low, high, default):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if num != num:  # NaN
        return default
    return max(low, min(high, num))


def render_html_to_pdf(html_content, width_mm, height_mm, margin_mm, temp_dir, idx):
    browser = find_browser()
    html_path = Path(temp_dir) / f"job_{idx}.html"
    pdf_path = Path(temp_dir) / f"job_{idx}.pdf"

    # Inject explicit @page size so Chrome never defaults to A4/Letter.
    page_style = (
        f"<style>@page{{size:{width_mm}mm {height_mm}mm;margin:{margin_mm}mm;}}"
        f"html,body{{margin:0;padding:0;background:#fff;}}</style>"
    )
    if "</head>" in html_content.lower():
        pos = html_content.lower().rfind("</head>")
        injected = html_content[:pos] + page_style + html_content[pos:]
    else:
        injected = f"<!doctype html><html><head><meta charset='utf-8'>{page_style}</head><body>{html_content}</body></html>"

    html_path.write_text(injected, encoding="utf-8")

    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--allow-file-access-from-files",
        "--virtual-time-budget=4000",
        f"--print-to-pdf={pdf_path}",
        html_path.resolve().as_uri(),
    ]
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=30,
        creationflags=creation_flags,
    )
    if res.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        raise RuntimeError(
            f"Headless browser failed to render PDF (code {res.returncode})."
        )
    return pdf_path


def rasterize_pdf_pages(pdf_path, dpi, orientation, high_contrast, darkness=128):
    images = []
    threshold = int(max(60, min(220, darkness)))
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        scale = dpi / 72.0
        for page_index in range(len(pdf)):
            page = pdf[page_index]
            bitmap = page.render(scale=scale)
            img = bitmap.to_pil().convert("RGB")
            if orientation == "landscape" and img.height > img.width:
                img = img.rotate(90, expand=True)
            if high_contrast:
                # Crisp monochrome conversion; default 128 preserves thin white Code 128 spaces!
                gray = img.convert("L")
                img = gray.point(lambda p, t=threshold: 0 if p < t else 255, mode="1").convert("RGB")
            images.append(img)
    finally:
        pdf.close()
    return images


def _create_printer_dc_for_size(printer_name, width_mm, height_mm):
    """Create a printer DC with per-job custom paper dimensions so Windows GDI
    never silently shrinks a 50.8x25.4 mm label into a 40x30 mm driver default.
    Does NOT modify the permanent Windows printer settings.
    """
    hprinter = None
    try:
        hprinter = win32print.OpenPrinter(printer_name)
        info = win32print.GetPrinter(hprinter, 2)
        dm = info.get("pDevMode")
        if dm is not None:
            dm.PaperSize = win32con.DMPAPER_USER  # 256
            dm.PaperWidth = max(100, int(round(width_mm * 10.0)))   # tenths of mm
            dm.PaperLength = max(100, int(round(height_mm * 10.0))) # tenths of mm
            dm.Orientation = win32con.DMORIENT_PORTRAIT
            dm.Fields |= (
                win32con.DM_PAPERSIZE
                | win32con.DM_PAPERWIDTH
                | win32con.DM_PAPERLENGTH
                | win32con.DM_ORIENTATION
            )
            win32print.DocumentProperties(
                0,
                hprinter,
                printer_name,
                dm,
                dm,
                win32con.DM_IN_BUFFER | win32con.DM_OUT_BUFFER,
            )
            hdc_handle = win32gui.CreateDC("WINSPOOL", printer_name, dm)
            return win32ui.CreateDCFromHandle(hdc_handle), True
    except Exception as exc:
        log.warning("Could not apply per-job DEVMODE size %.1fx%.1f mm on '%s': %s", width_mm, height_mm, printer_name, exc)
    finally:
        if hprinter is not None:
            try:
                win32print.ClosePrinter(hprinter)
            except Exception:
                pass
    hdc = win32ui.CreateDC()
    hdc.CreatePrinterDC(printer_name)
    return hdc, False


def send_images_to_printer(printer_name, images, width_mm, height_mm, copies, job_title, fit_to_page):
    hdc, used_devmode = _create_printer_dc_for_size(printer_name, width_mm, height_mm)
    dpi_x, dpi_y = 203, 203
    scaled_warning = ""
    try:
        dpi_x = hdc.GetDeviceCaps(win32con.LOGPIXELSX) or 203
        dpi_y = hdc.GetDeviceCaps(win32con.LOGPIXELSY) or 203
        printable_w = hdc.GetDeviceCaps(win32con.HORZRES)
        printable_h = hdc.GetDeviceCaps(win32con.VERTRES)

        target_w_px = max(1, int(round((width_mm / 25.4) * dpi_x)))
        target_h_px = max(1, int(round((height_mm / 25.4) * dpi_y)))

        hdc.StartDoc(job_title[:120] or "Artyflakes POS Print")
        try:
            for _ in range(copies):
                for img in images:
                    hdc.StartPage()
                    # Map image at exact 1:1 physical mm size unless it exceeds printable area or scaling requested.
                    if fit_to_page or target_w_px > printable_w or target_h_px > printable_h:
                        ratio = min(printable_w / img.width, printable_h / img.height)
                        if not fit_to_page and ratio < 0.99:
                            scaled_warning = (
                                f"Driver printable area ({printable_w}x{printable_h} dots) is smaller than "
                                f"label ({target_w_px}x{target_h_px} dots); image scaled to {ratio*100:.1f}%. "
                                f"Set Windows printer stock to {width_mm:.1f}x{height_mm:.1f} mm to prevent barcode merging."
                            )
                            log.warning(scaled_warning)
                    else:
                        ratio = min(target_w_px / img.width, target_h_px / img.height)
                    draw_w = max(1, int(round(img.width * ratio)))
                    draw_h = max(1, int(round(img.height * ratio)))

                    dib = ImageWin.Dib(img)
                    dib.draw(hdc.GetHandleOutput(), (0, 0, draw_w, draw_h))
                    hdc.EndPage()
            hdc.EndDoc()
        except Exception:
            try:
                hdc.AbortDoc()
            except Exception:
                pass
            raise
    finally:
        try:
            hdc.DeleteDC()
        except Exception:
            pass
    return dpi_x, dpi_y, printable_w, printable_h, used_devmode, scaled_warning


class PrintAgentHandler(BaseHTTPRequestHandler):
    server_version = f"ArtyflakesPrintAgent/{AGENT_VERSION}"

    def log_message(self, format, *args):
        log.info("%s - %s", self.address_string(), format % args)

    def _set_cors(self):
        origin = (self.headers.get("Origin") or "").strip()
        if origin and is_origin_allowed(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
            self.send_header("Access-Control-Allow-Credentials", "true")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Requested-With")
            # Required by Chromium Private Network Access when HTTPS cloud POS calls http://127.0.0.1
            self.send_header("Access-Control-Allow-Private-Network", "true")

    def _send_json(self, status, payload):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self._set_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _check_origin(self):
        origin = (self.headers.get("Origin") or "").strip()
        if origin and not is_origin_allowed(origin):
            self._send_json(403, {"ok": False, "error": f"Origin not allowed: {origin}"})
            return False
        return True

    def do_OPTIONS(self):
        if not self._check_origin():
            return
        self.send_response(204)
        self._set_cors()
        self.end_headers()

    def do_GET(self):
        if not self._check_origin():
            return
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path in ("/", "/health"):
            try:
                printers, default_name, details, recommended = inspect_windows_printers(include_dc=False)
                browser = find_browser()
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
                return
            self._send_json(
                200,
                {
                    "ok": True,
                    "agent": "artyflakes-print-agent",
                    "version": AGENT_VERSION,
                    "default_printer": default_name,
                    "printer_count": len(printers),
                    "online_count": sum(1 for d in details if d["online"] and not d["is_virtual"]),
                    "recommended": recommended,
                    "browser": Path(browser).name,
                },
            )
            return
        if path == "/printers":
            try:
                printers, default_name, details, recommended = inspect_windows_printers(include_dc=True)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
                return
            self._send_json(
                200,
                {
                    "ok": True,
                    "printers": printers,
                    "default_printer": default_name,
                    "details": details,
                    "recommended": recommended,
                },
            )
            return
        self._send_json(404, {"ok": False, "error": "Endpoint not found."})

    def do_POST(self):
        if not self._check_origin():
            return
        path = urlparse(self.path).path.rstrip("/")
        if path != "/print":
            self._send_json(404, {"ok": False, "error": "Endpoint not found."})
            return

        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_BODY_BYTES:
            self._send_json(400, {"ok": False, "error": "Invalid or oversized print payload."})
            return

        try:
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._send_json(400, {"ok": False, "error": "Print request must be valid JSON."})
            return

        if not isinstance(data, dict):
            self._send_json(400, {"ok": False, "error": "Invalid print request object."})
            return

        pages_html = data.get("html_pages")
        if not isinstance(pages_html, list) or not pages_html:
            self._send_json(400, {"ok": False, "error": "No HTML pages provided for printing."})
            return
        if len(pages_html) > MAX_PAGES or any(not isinstance(p, str) or not p.strip() for p in pages_html):
            self._send_json(400, {"ok": False, "error": f"Provide between 1 and {MAX_PAGES} valid HTML pages."})
            return

        try:
            available, default_printer, details, recommended = inspect_windows_printers(include_dc=True)
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": f"Could not list Windows printers: {exc}"})
            return
        if not available:
            self._send_json(400, {"ok": False, "error": "No Windows printers are installed on this computer."})
            return

        doc_type = str(data.get("docType") or "receipt").strip().lower()
        if doc_type not in ("label", "receipt", "invoice", "report"):
            doc_type = "receipt"
        auto_name = recommended.get(doc_type) or ""
        requested_printer = str(data.get("printer") or "").strip()
        auto_selected = False
        auto_reason = ""
        if requested_printer:
            if requested_printer in available:
                printer_name = requested_printer
            elif auto_name and auto_name in available:
                printer_name = auto_name
                auto_selected = True
                auto_reason = f'Saved printer "{requested_printer}" was unavailable; auto-selected "{auto_name}".'
                log.warning(auto_reason)
            else:
                self._send_json(
                    400,
                    {
                        "ok": False,
                        "error": f'Printer "{requested_printer}" is disconnected or unavailable.',
                        "available": available,
                        "recommended": recommended,
                    },
                )
                return
        else:
            if auto_name and auto_name in available:
                printer_name = auto_name
                auto_selected = True
                auto_reason = f'Auto-detected {doc_type} printer "{auto_name}".'
            elif doc_type in ("invoice", "report"):
                self._send_json(
                    400,
                    {
                        "ok": False,
                        "error": "No physical A4/document printer detected. Connect one or choose a printer (e.g., Microsoft Print to PDF) in Printer Setup.",
                        "available": available,
                        "recommended": recommended,
                    },
                )
                return
            else:
                printer_name = default_printer if default_printer in available else available[0]
                auto_selected = True
                auto_reason = f'No dedicated {doc_type} printer matched; using default "{printer_name}".'

        width_mm = clamp_float(data.get("widthMm"), 10.0, 600.0, 50.8)
        height_mm = clamp_float(data.get("heightMm"), 10.0, 1000.0, 25.4)
        margin_mm = clamp_float(data.get("marginMm"), 0.0, 50.0, 0.0)
        copies = int(clamp_float(data.get("copies"), 1, MAX_COPIES, 1))
        density = int(data.get("density") or 203)
        if density not in ALLOWED_DENSITIES:
            density = 203
        orientation = str(data.get("orientation") or "portrait").strip().lower()
        if orientation not in ALLOWED_ORIENTATIONS:
            orientation = "portrait"
        rasterize = bool(data.get("rasterize", False))
        darkness = int(clamp_float(data.get("darkness"), 60, 220, 128))
        scale_content = bool(data.get("scaleContent", False))
        title = str(data.get("title") or "Artyflakes POS Print").strip()[:120]

        started = time.monotonic()
        with _print_lock:
            try:
                all_images = []
                with tempfile.TemporaryDirectory(prefix="artyflakes_print_") as tmp:
                    for idx, html_str in enumerate(pages_html):
                        pdf_path = render_html_to_pdf(
                            html_str, width_mm, height_mm, margin_mm, tmp, idx
                        )
                        all_images.extend(
                            rasterize_pdf_pages(
                                pdf_path, density, orientation, high_contrast=rasterize, darkness=darkness
                            )
                        )
                if not all_images:
                    raise RuntimeError("Rendered document produced zero printable pages.")

                driver_dpi_x, driver_dpi_y, printable_w, printable_h, used_devmode, scaled_warning = send_images_to_printer(
                    printer_name=printer_name,
                    images=all_images,
                    width_mm=width_mm,
                    height_mm=height_mm,
                    copies=copies,
                    job_title=title,
                    fit_to_page=scale_content,
                )
            except Exception as exc:
                log.exception("Print job failed for printer=%s", printer_name)
                self._send_json(500, {"ok": False, "error": str(exc)})
                return

        elapsed_ms = int((time.monotonic() - started) * 1000)
        log.info(
            "Printed %d page(s) x %d copy/ies to '%s' (%.1fx%.1f mm, %d DPI, darkness=%d, driver=%dx%d area=%dx%d devmode=%s) in %d ms",
            len(all_images), copies, printer_name, width_mm, height_mm, density, darkness,
            driver_dpi_x, driver_dpi_y, printable_w, printable_h, used_devmode, elapsed_ms,
        )
        payload = {
            "ok": True,
            "printer": printer_name,
            "doc_type": doc_type,
            "auto_selected": auto_selected,
            "auto_reason": auto_reason,
            "pages": len(all_images),
            "copies": copies,
            "driver_dpi_x": driver_dpi_x,
            "driver_dpi_y": driver_dpi_y,
            "printable_w": printable_w,
            "printable_h": printable_h,
            "used_devmode": used_devmode,
            "elapsed_ms": elapsed_ms,
        }
        if scaled_warning:
            payload["warning"] = scaled_warning
        self._send_json(200, payload)


def main():
    printers, default_name = list_windows_printers()
    browser = find_browser()
    log.info("Artyflakes Local Print Agent v%s", AGENT_VERSION)
    log.info("Listening on http://%s:%d (localhost only)", HOST, PORT)
    log.info("Renderer: %s", browser)
    log.info("Default printer: %s | Found %d printer(s): %s", default_name, len(printers), printers)
    log.info("Allowed origins: %s", ALLOWED_ORIGINS)

    server = ThreadingHTTPServer((HOST, PORT), PrintAgentHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Shutting down print agent...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
