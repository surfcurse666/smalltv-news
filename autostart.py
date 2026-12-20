"""Управление автозапуском в Windows (реестр HKCU\\...\\Run)."""

from __future__ import annotations

import logging
from pathlib import Path
import sys

logger = logging.getLogger(__name__)

APP_REG_NAME = "SmallTVNews"
RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _startup_command() -> str:
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return f'"{exe}" --minimized'

    py = Path(sys.executable).resolve()
    pyw = py.with_name("pythonw.exe")
    runner = pyw if pyw.exists() else py
    script = Path(__file__).resolve().parent / "desktop_app.py"
    return f'"{runner}" "{script}" --minimized'


def is_autostart_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, APP_REG_NAME)
            return bool(val)
    except OSError:
        return False


def set_autostart(enabled: bool) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                winreg.SetValueEx(key, APP_REG_NAME, 0, winreg.REG_SZ, _startup_command())
                logger.info("Автозапуск Windows включён")
            else:
                try:
                    winreg.DeleteValue(key, APP_REG_NAME)
                except FileNotFoundError:
                    pass
                logger.info("Автозапуск Windows выключен")
        return True
    except OSError as exc:
        logger.warning("Не удалось изменить автозапуск Windows: %s", exc)
        return False
