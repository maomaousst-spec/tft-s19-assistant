"""URL protocol whitelist helper to prevent Windows shell/file protocol execution via webbrowser.open."""
from __future__ import annotations

import webbrowser
from urllib.parse import urlparse


def is_safe_url(url: str, *, allow_mailto: bool = False) -> bool:
    """Allow strictly validated https:// URLs (and optionally mailto: links)."""
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u or len(u) > 2048 or any(ch in u for ch in ("\r", "\n", "\x00")):
        return False
    parsed = urlparse(u)
    scheme = (parsed.scheme or "").lower()
    if scheme == "https":
        return bool(parsed.netloc) and "@" not in parsed.netloc
    if allow_mailto and scheme == "mailto":
        return bool(parsed.path) and "@" in parsed.path
    return False


def safe_open_url(url: str, *, allow_mailto: bool = False) -> bool:
    """Open URL in the system default handler ONLY if it passes strict protocol validation."""
    if not is_safe_url(url, allow_mailto=allow_mailto):
        return False
    return bool(webbrowser.open(url.strip()))
