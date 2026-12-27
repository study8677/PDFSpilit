"""Unicode labels only. Never use these values as storage keys."""

import re
import unicodedata

_RESERVED = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[0-9¹²³])", re.I)


def display_name(filename: str) -> str:
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    stem = unicodedata.normalize("NFC", re.sub(r"\.pdf\Z", "", basename, flags=re.I))
    stem = "".join(
        ch
        for ch in stem
        if ch not in '<>:"/\\|?*\u2028\u2029' and not unicodedata.category(ch).startswith("C")
    )
    stem = re.sub(r"\.{2,}", "_", stem.strip(" ."))
    stem = stem[:100].encode()[:180].decode(errors="ignore").rstrip(" .")
    if not stem or _RESERVED.fullmatch(stem.partition(".")[0].rstrip()):
        stem = "document"
    return f"{stem}.pdf"
