"""Asynchronous disk + memory image cache for QPixmap icons."""
from __future__ import annotations

import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Optional, Set

import requests
from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QPixmap

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/132.0.0.0 Safari/537.36"
    )
}
_RETRY_FAILED_AFTER_SEC = 60.0


class ImageCache(QObject):
    image_loaded = Signal(str)  # emits url when downloaded & ready

    def __init__(self, cache_dir: Path, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.img_dir = cache_dir / "images"
        self.img_dir.mkdir(parents=True, exist_ok=True)
        self._mem: Dict[str, QPixmap] = {}
        self._scaled: Dict[tuple[str, int, int], QPixmap] = {}
        self._lock = threading.Lock()
        self._inflight: Set[str] = set()
        self._failed_at: Dict[str, float] = {}
        self._closed = False
        self._pool = ThreadPoolExecutor(max_workers=10, thread_name_prefix="imgcache")

    def shutdown(self) -> None:
        self._closed = True
        try:
            self._pool.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass

    def _path_for(self, url: str) -> Path:
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self.img_dir / f"{h}.bin"

    def _can_schedule(self, url: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if self._closed or url in self._inflight:
                return False
            ts = self._failed_at.get(url)
            if ts is not None and (now - ts) < _RETRY_FAILED_AFTER_SEC:
                return False
            self._inflight.add(url)
            return True

    def get_pixmap(self, url: str, width: int = 0, height: int = 0) -> Optional[QPixmap]:
        if not url:
            return None
        if url in self._mem:
            pm = self._mem[url]
            return self._scale(url, pm, width, height)

        disk = self._path_for(url)
        if disk.exists() and disk.stat().st_size > 0:
            pm = QPixmap()
            if pm.load(str(disk)) and not pm.isNull():
                self._mem[url] = pm
                return self._scale(url, pm, width, height)

        if self._can_schedule(url):
            try:
                self._pool.submit(self._download, url, disk)
            except Exception:
                with self._lock:
                    self._inflight.discard(url)
        return None

    def _scale(self, url: str, pm: QPixmap, w: int, h: int) -> QPixmap:
        if w <= 0 or h <= 0:
            return pm
        key = (url, w, h)
        if key not in self._scaled:
            self._scaled[key] = pm.scaled(
                w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
        return self._scaled[key]

    def _download(self, url: str, disk: Path) -> None:
        if self._closed or not isinstance(url, str) or not url.startswith("https://"):
            with self._lock:
                self._inflight.discard(url)
                self._failed_at[url] = time.monotonic()
            return
        try:
            r = requests.get(url, headers=HEADERS, timeout=10)
            if r.status_code == 200 and len(r.content) > 64:
                tmp = disk.with_name(f"{disk.name}.{threading.get_ident()}.tmp")
                tmp.write_bytes(r.content)
                tmp.replace(disk)
                with self._lock:
                    self._inflight.discard(url)
                    self._failed_at.pop(url, None)
                if not self._closed:
                    self.image_loaded.emit(url)
                return
        except Exception:
            pass
        with self._lock:
            self._inflight.discard(url)
            self._failed_at[url] = time.monotonic()

    def prefetch(self, urls: list[str]) -> None:
        for u in urls:
            if not u or u in self._mem:
                continue
            disk = self._path_for(u)
            if not (disk.exists() and disk.stat().st_size > 0):
                if self._can_schedule(u):
                    try:
                        self._pool.submit(self._download, u, disk)
                    except Exception:
                        with self._lock:
                            self._inflight.discard(u)
