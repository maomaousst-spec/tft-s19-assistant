"""Asynchronous disk + memory image cache for QPixmap icons."""
from __future__ import annotations

import hashlib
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


class ImageCache(QObject):
    image_loaded = Signal(str)  # emits url when downloaded & ready

    def __init__(self, cache_dir: Path, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.img_dir = cache_dir / "images"
        self.img_dir.mkdir(parents=True, exist_ok=True)
        self._mem: Dict[str, QPixmap] = {}
        self._scaled: Dict[tuple[str, int, int], QPixmap] = {}
        self._inflight: Set[str] = set()
        self._failed: Set[str] = set()
        self._pool = ThreadPoolExecutor(max_workers=10, thread_name_prefix="imgcache")

    def _path_for(self, url: str) -> Path:
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()
        return self.img_dir / f"{h}.bin"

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

        if url not in self._inflight and url not in self._failed:
            self._inflight.add(url)
            self._pool.submit(self._download, url, disk)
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
        if not isinstance(url, str) or not url.startswith("https://"):
            self._inflight.discard(url)
            self._failed.add(url)
            return
        try:
            r = requests.get(url, headers=HEADERS, timeout=10)
            if r.status_code == 200 and len(r.content) > 64:
                tmp = disk.with_suffix(".tmp")
                tmp.write_bytes(r.content)
                tmp.replace(disk)
                self._inflight.discard(url)
                self.image_loaded.emit(url)
                return
        except Exception:
            pass
        self._inflight.discard(url)
        self._failed.add(url)

    def prefetch(self, urls: list[str]) -> None:
        for u in urls:
            if not u or u in self._mem or u in self._inflight or u in self._failed:
                continue
            disk = self._path_for(u)
            if not (disk.exists() and disk.stat().st_size > 0):
                self._inflight.add(u)
                self._pool.submit(self._download, u, disk)
