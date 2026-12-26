"""Десктоп-приложение SmallTV-Ultra v2.0: защита от двойного запуска (Mutex), WebView2 и системный трей."""

from __future__ import annotations

import argparse
import ctypes
import logging
import sys
import threading
import urllib.request

from PIL import Image, ImageDraw
import pystray
import webview

import config
from i18n import tr
from main import AppController
from web_ui import start_web_server

logger = logging.getLogger("smalltv.desktop")

_MUTEX_HANDLE = None
ERROR_ALREADY_EXISTS = 183


def acquire_single_instance() -> bool:
    """Гарантирует, что запущена только ОДНА копия SmallTV-News.exe.
    Если копия уже работает в трее — просит её показать окно и завершает дубликат.
    """
    global _MUTEX_HANDLE
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    _MUTEX_HANDLE = kernel32.CreateMutexW(None, False, "Local\\SmallTV_Ultra_Control_Center_v2")
    if kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            req = urllib.request.Request(
                f"http://{config.WEB_HOST}:{config.WEB_PORT}/api/window/show",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            opener.open(req, timeout=1.5).read()
        except Exception:
            pass
        return False
    return True


def build_tray_image(size: int = 64) -> Image.Image:
    """Генерирует чёткую иконку для системного трея."""
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((6, 6, s - 6, s - 6), radius=24, fill=(14, 22, 38, 255), outline=(56, 189, 248, 255), width=6)
    d.rounded_rectangle((18, 18, s - 18, s - 22), radius=12, fill=(8, 12, 22, 255))
    pts = [(26, s - 38), (48, s - 56), (66, s - 46), (s - 30, 34)]
    d.line(pts, fill=(34, 197, 94, 255), width=8, joint="curve")
    lx, ly = pts[-1]
    d.ellipse((lx - 9, ly - 9, lx + 9, ly + 9), fill=(255, 255, 255, 255), outline=(34, 197, 94, 255), width=3)
    return img.resize((size, size), Image.Resampling.LANCZOS)


def run_desktop(minimized: bool = False) -> int:
    if not acquire_single_instance():
        return 0

    controller = AppController()
    server = start_web_server(controller, host=config.WEB_HOST, port=config.WEB_PORT)
    port = server.server_address[1]
    url = f"http://{config.WEB_HOST}:{port}"

    worker = threading.Thread(target=controller.run_forever, name="DataScheduler", daemon=True)
    worker.start()

    quitting = threading.Event()
    window_ref: list[webview.Window] = []
    tray_ref: list[pystray.Icon] = []

    def lang() -> str:
        return str(controller.settings.get("ui_lang", "ru"))

    def show_window(_icon=None, _item=None) -> None:
        if window_ref:
            try:
                window_ref[0].show()
                window_ref[0].restore()
            except Exception:
                pass

    controller.set_window_show_callback(show_window)

    def quit_app(_icon=None, _item=None) -> None:
        if quitting.is_set():
            return
        quitting.set()
        controller.stop()
        if tray_ref:
            try:
                tray_ref[0].stop()
            except Exception:
                pass
        try:
            server.shutdown()
        except Exception:
            pass
        if window_ref:
            try:
                window_ref[0].destroy()
            except Exception:
                pass

    menu = pystray.Menu(
        pystray.MenuItem(lambda _i: tr(lang(), "tray_open"), show_window, default=True),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _i: tr(lang(), "tray_weather"), lambda _ic, _it: controller.enqueue_action("show_weather")),
        pystray.MenuItem(lambda _i: tr(lang(), "tray_radar"), lambda _ic, _it: controller.enqueue_action("show_radar")),
        pystray.MenuItem(lambda _i: tr(lang(), "tray_chart"), lambda _ic, _it: controller.enqueue_action("show_chart")),
        pystray.MenuItem(lambda _i: tr(lang(), "tray_news"), lambda _ic, _it: controller.enqueue_action("show_news")),
        pystray.MenuItem(lambda _i: tr(lang(), "tray_board"), lambda _ic, _it: controller.enqueue_action("show_board")),
        pystray.MenuItem(lambda _i: tr(lang(), "tray_pet"), lambda _ic, _it: controller.enqueue_action("show_pet")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem(lambda _i: tr(lang(), "tray_exit"), quit_app),
    )

    tray = pystray.Icon("SmallTV-News", build_tray_image(64), "SmallTV-Ultra v2.0 • Control Center", menu)
    tray_ref.append(tray)
    tray.run_detached()

    window = webview.create_window(
        "SmallTV-Ultra v2.0 • Control Center",
        url,
        width=1180,
        height=800,
        min_size=(880, 620),
        background_color="#060a12",
        hidden=minimized,
    )
    window_ref.append(window)

    def on_closing():
        if quitting.is_set():
            return True
        try:
            window.hide()
        except Exception:
            pass
        return False

    window.events.closing += on_closing

    try:
        webview.start(gui="edgechromium" if sys.platform == "win32" else None)
    finally:
        quit_app()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="SmallTV-Ultra v2.0 Desktop App")
    parser.add_argument("--minimized", action="store_true", help="Запустить свёрнутым в системный трей")
    args = parser.parse_args()
    return run_desktop(minimized=args.minimized)


if __name__ == "__main__":
    sys.exit(main())
