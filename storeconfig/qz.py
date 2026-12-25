"""Official QZ Tray certificate and RSA-SHA512 request signing helpers.

Private keys are read exclusively from server-side environment variables or
files outside static/media roots and are NEVER sent to the browser.
"""

import base64
from pathlib import Path
from urllib.parse import urlparse

from django.conf import settings

MAX_SIGN_PAYLOAD_BYTES = 65536


class QzConfigError(Exception):
    """Raised when QZ Tray certificate signing is not configured or unavailable."""


def _cfg():
    return getattr(settings, "QZ_TRAY", None) or {}


def _read_pem(inline_value, path_value, label):
    inline_text = str(inline_value or "").strip()
    if inline_text:
        return inline_text.replace("\\n", "\n")
    path_text = str(path_value or "").strip()
    if path_text:
        p = Path(path_text)
        if not p.is_file():
            raise QzConfigError(f"Configured QZ Tray {label} file was not found on the server.")
        try:
            return p.read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise QzConfigError(f"Could not read configured QZ Tray {label} file.") from exc
    return ""


def get_signing_status():
    """Return safe, non-secret status metadata for the Printer Settings UI."""
    cfg = _cfg()
    enabled = bool(cfg.get("ENABLED", True))
    cert_configured = bool(cfg.get("CERT_PEM") or cfg.get("CERT_PATH"))
    key_configured = bool(cfg.get("KEY_PEM") or cfg.get("KEY_PATH"))
    crypto_available = False
    try:
        import cryptography  # noqa: F401

        crypto_available = True
    except ImportError:
        crypto_available = False
    return {
        "enabled": enabled,
        "cert_configured": cert_configured,
        "key_configured": key_configured,
        "crypto_available": crypto_available,
        "signed_mode": enabled and cert_configured and key_configured and crypto_available,
    }


def is_origin_allowed(request):
    """Restrict QZ Tray certificate/signing requests to trusted application origins."""
    req_host = (request.get_host() or "").strip().lower()
    origin = (request.headers.get("Origin") or "").strip()
    referer = (request.headers.get("Referer") or "").strip()
    candidate = origin or referer
    if not candidate:
        return True  # Same-origin navigation/fetch without Origin/Referer header (CSRF still enforced on POST)

    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False

    candidate_origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
    if parsed.netloc.lower() == req_host:
        return True

    allowed = _cfg().get("ALLOWED_ORIGINS") or []
    for entry in allowed:
        entry = str(entry or "").strip().lower().rstrip("/")
        if not entry:
            continue
        if entry == candidate_origin:
            return True
        if "*." in entry:
            e_parsed = urlparse(entry)
            suffix = e_parsed.netloc.lstrip("*")
            if parsed.scheme.lower() == e_parsed.scheme and parsed.netloc.lower().endswith(suffix):
                return True
    return False


def get_public_certificate():
    cfg = _cfg()
    if not cfg.get("ENABLED", True):
        raise QzConfigError("QZ Tray direct printing is disabled in server configuration.")
    cert = _read_pem(cfg.get("CERT_PEM"), cfg.get("CERT_PATH"), "certificate")
    if not cert:
        raise QzConfigError(
            "QZ Tray public certificate is not configured on this server. "
            "Set QZ_CERT_PATH or QZ_CERT_PEM in .env for silent signed printing."
        )
    if "BEGIN CERTIFICATE" not in cert:
        raise QzConfigError("Configured QZ Tray certificate is not a valid PEM certificate.")
    return cert


def sign_message(message):
    """Sign a QZ Tray challenge string with RSA-SHA512 and return base64."""
    cfg = _cfg()
    if not cfg.get("ENABLED", True):
        raise QzConfigError("QZ Tray direct printing is disabled in server configuration.")
    if not isinstance(message, str) or not message:
        raise ValueError("Missing challenge payload to sign.")
    raw = message.encode("utf-8")
    if len(raw) > MAX_SIGN_PAYLOAD_BYTES:
        raise ValueError("Challenge payload exceeds the maximum allowed size.")

    key_pem = _read_pem(cfg.get("KEY_PEM"), cfg.get("KEY_PATH"), "private key")
    if not key_pem:
        raise QzConfigError(
            "QZ Tray private signing key is not configured on this server. "
            "Set QZ_PRIVATE_KEY_PATH or QZ_PRIVATE_KEY_PEM in .env."
        )

    try:
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import padding
    except ImportError as exc:
        raise QzConfigError(
            "Python 'cryptography' package is required on the server for QZ Tray message signing. "
            "Install it with: pip install cryptography"
        ) from exc

    passphrase_raw = str(cfg.get("KEY_PASSPHRASE") or "")
    passphrase = passphrase_raw.encode("utf-8") if passphrase_raw else None
    try:
        private_key = serialization.load_pem_private_key(key_pem.encode("utf-8"), password=passphrase)
    except Exception as exc:
        raise QzConfigError("Could not load the configured QZ Tray private key.") from exc

    try:
        signature = private_key.sign(raw, padding.PKCS1v15(), hashes.SHA512())
    except Exception as exc:
        raise QzConfigError("Failed to sign QZ Tray challenge with the configured key.") from exc

    return base64.b64encode(signature).decode("ascii")
