from __future__ import annotations

import os
import sys
from pathlib import Path
from tkinter import messagebox

import webview

from studio.web_bridge import ClientBridge, MediaServer


def _ui_index() -> Path:
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS"))
    else:
        root = Path(__file__).resolve().parent.parent
    index = root / "ui" / "dist" / "index.html"
    if not index.is_file():
        raise FileNotFoundError(
            "Chưa tìm thấy giao diện đã build. Chạy client\\run.bat để tạo giao diện.",
        )
    return index


def run() -> None:
    media_server = MediaServer()
    bridge = ClientBridge(media_server)
    window = webview.create_window(
        "VideoForge AI",
        _ui_index().as_uri(),
        js_api=bridge,
        width=1480,
        height=920,
        min_size=(960, 680),
        background_color="#0f1115",
    )
    bridge._window = window
    try:
        webview.start(
            debug=os.environ.get("STUDIO_DEBUG") == "1",
            gui="edgechromium",
        )
    finally:
        media_server.close()


def main() -> None:
    try:
        run()
    except Exception as exc:
        messagebox.showerror(
            "Không mở được VideoForge AI",
            f"Không thể khởi động giao diện desktop.\n\n{exc}",
        )
        raise

