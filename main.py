"""Entry point for the compliant S19+ TFT Informational Overlay Assistant."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from overlay_app import TFTAssistantController


def main() -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    if getattr(sys, "frozen", False):
        base_dir = Path(sys.executable).resolve().parent
    else:
        base_dir = Path(__file__).resolve().parent
    controller = TFTAssistantController(base_dir, app)
    controller.start(force_refresh=("--refresh" in sys.argv))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
