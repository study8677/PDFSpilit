"""Configuration shared by the CLI and WSGI application."""

import os
import secrets
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
PROCESS_KEY = secrets.token_bytes(32)
MIB = 1024 * 1024


def enabled(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def setting(name: str, default: str = "") -> str:
    return os.getenv(f"PDFSPLIT_{name}", "").strip() or default


def storage_root() -> Path | None:
    configured = setting("STORAGE_ROOT")
    if configured:
        return Path(configured)
    if (PACKAGE.parent / "pyproject.toml").is_file() and os.access(PACKAGE, os.W_OK):
        return PACKAGE / "instance"
    return None


def defaults() -> dict[str, object]:
    return {
        "HOST": setting("HOST", "127.0.0.1"),
        "PORT": int(setting("PORT", "5000")),
        "DEBUG": enabled("PDFSPLIT_DEBUG"),
        "SECRET_KEY": setting("SECRET_KEY") or PROCESS_KEY,
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": enabled("PDFSPLIT_SESSION_COOKIE_SECURE"),
        "STORAGE_ROOT": storage_root(),
        "UPLOAD_TTL_SECONDS": int(setting("UPLOAD_TTL_SECONDS", "1800")),
        "COLLECT_INTERVAL_SECONDS": int(setting("COLLECT_INTERVAL_SECONDS", "20")),
        "MAX_CONTENT_LENGTH": 50 * MIB,
        "MAX_FORM_PARTS": 12,
        "MAX_PAGES": 2000,
        "MAX_RANGES": 200,
        "MAX_OUTPUT_FILES": 500,
        "MAX_TOTAL_OUTPUT_PAGES": 2000,
        "MAX_OUTPUT_ZIP_BYTES": 256 * MIB,
        "MAX_OUTPUT_PDF_BYTES": 512 * MIB,
    }
