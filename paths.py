"""Пути к данным приложения (работает одинаково в .py и в собранном .exe)."""

from __future__ import annotations

from pathlib import Path
import sys


def app_dir() -> Path:
    """Папка для пользовательских файлов (settings.json, state.json, pet_state.json, output/)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    """Папка с ресурсами приложения (внутри _MEIPASS при сборке --onefile)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent
