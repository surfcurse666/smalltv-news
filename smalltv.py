"""Потокобезопасный клиент HTTP API стоковой прошивки GeekMagic SmallTV-Ultra."""

from __future__ import annotations

import logging
from pathlib import Path
import threading
import time
import requests

import config

logger = logging.getLogger(__name__)


class SmallTVClient:
    def __init__(self, base_url: str = config.DEVICE_URL) -> None:
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        # Локальный IP устройства всегда открываем напрямую, минуя прокси/VPN.
        # Connection: close критично для ESP8266 — иначе keep-alive сокеты забивают веб-сервер кубика.
        self.session.trust_env = False
        self.session.headers.update({"Connection": "close"})
        self._lock = threading.Lock()
        self._last_shown: str | None = None

    def set_base_url(self, base_url: str) -> None:
        with self._lock:
            self.base_url = base_url.rstrip("/")
            self._last_shown = None

    def check_connection(self) -> bool:
        """Проверяет, отвечает ли веб-интерфейс SmallTV-Ultra."""
        with self._lock:
            try:
                resp = self.session.get(f"{self.base_url}/", timeout=config.HTTP_TIMEOUT)
                resp.raise_for_status()
                logger.info("SmallTV-Ultra доступен (%s, HTTP %s)", self.base_url, resp.status_code)
                return True
            except requests.RequestException as exc:
                logger.error("Не удалось подключиться к %s: %s", self.base_url, exc)
                return False

    def get_free_space(self) -> dict | None:
        with self._lock:
            try:
                resp = self.session.get(f"{self.base_url}/space.json", timeout=config.HTTP_TIMEOUT)
                resp.raise_for_status()
                return resp.json()
            except Exception:
                return None

    def set_brightness(self, value: int) -> bool:
        brt = max(5, min(100, int(value)))
        with self._lock:
            try:
                resp = self.session.get(
                    f"{self.base_url}/set",
                    params={"brt": str(brt)},
                    timeout=config.HTTP_TIMEOUT,
                )
                resp.raise_for_status()
                logger.info("Яркость экрана установлена: %d%%", brt)
                return True
            except requests.RequestException as exc:
                logger.warning("Не удалось установить яркость %d: %s", brt, exc)
                return False

    def _get_current_theme_unlocked(self) -> int | None:
        try:
            resp = self.session.get(f"{self.base_url}/app.json", timeout=config.HTTP_TIMEOUT)
            resp.raise_for_status()
            return int(resp.json().get("theme"))
        except Exception:
            return None

    def get_current_theme(self) -> int | None:
        with self._lock:
            return self._get_current_theme_unlocked()

    def _set_theme_unlocked(self, theme_id: int) -> bool:
        try:
            resp = self.session.get(
                f"{self.base_url}/set",
                params={"theme": str(theme_id)},
                timeout=config.HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            return True
        except requests.RequestException as exc:
            logger.warning("Не удалось переключить тему theme=%s: %s", theme_id, exc)
            return False

    def set_theme(self, theme_id: int = config.PHOTO_THEME_ID) -> bool:
        with self._lock:
            return self._set_theme_unlocked(theme_id)

    def _delete_unlocked(self, filename: str) -> bool:
        try:
            resp = self.session.get(
                f"{self.base_url}/delete",
                params={"file": f"/image/{filename}"},
                timeout=config.HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            return True
        except requests.RequestException:
            return False

    def delete_file(self, filename: str) -> bool:
        with self._lock:
            return self._delete_unlocked(filename)

    def _show_unlocked(self, filename: str, ensure_theme: bool = True) -> bool:
        if ensure_theme and config.SEND_THEME_BEFORE_IMG:
            if self._get_current_theme_unlocked() != config.PHOTO_THEME_ID:
                self._set_theme_unlocked(config.PHOTO_THEME_ID)
                time.sleep(0.4)
        try:
            resp = self.session.get(
                f"{self.base_url}/set",
                params={"img": f"/image/{filename}"},
                timeout=config.HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            self._last_shown = filename
            logger.info("На экране показан /image/%s", filename)
            return True
        except requests.RequestException as exc:
            logger.error("Ошибка переключения экрана на %s: %s", filename, exc)
            return False

    def show_image(self, filename: str, ensure_theme: bool = True) -> bool:
        with self._lock:
            return self._show_unlocked(filename, ensure_theme=ensure_theme)

    def _upload_unlocked(self, data: bytes, filename: str, mime_type: str, retries: int = 2) -> bool:
        url = f"{self.base_url}/doUpload"
        for attempt in range(1, retries + 1):
            if self._last_shown == filename:
                fallback = (
                    config.DEVICE_CHART_FILENAME
                    if filename != config.DEVICE_CHART_FILENAME
                    else config.DEVICE_BOARD_FILENAME
                )
                self._show_unlocked(fallback, ensure_theme=False)
                time.sleep(0.4)

            self._delete_unlocked(filename)
            time.sleep(0.4)

            try:
                resp = self.session.post(
                    url,
                    params={"dir": "/image/"},
                    files={"file": (filename, data, mime_type)},
                    timeout=config.UPLOAD_TIMEOUT,
                )
                resp.raise_for_status()
                logger.info("Загружен %s (%.1f КБ)", filename, len(data) / 1024)
                return True
            except requests.RequestException as exc:
                logger.warning(
                    "Попытка %d/%d загрузки %s не удалась: %s",
                    attempt,
                    retries,
                    filename,
                    exc,
                )
                time.sleep(1.5)
        logger.error("Не удалось загрузить %s на SmallTV после %d попыток", filename, retries)
        return False

    def upload_image(self, data: bytes, filename: str, mime_type: str, retries: int = 2) -> bool:
        with self._lock:
            return self._upload_unlocked(data, filename, mime_type, retries=retries)

    def push_bytes(self, data: bytes, filename: str, mime_type: str) -> bool:
        """Атомарно загружает файл и сразу выводит его на экран."""
        with self._lock:
            if not self._upload_unlocked(data, filename, mime_type):
                return False
            time.sleep(0.5)
            return self._show_unlocked(filename)

    def push_file(self, path: str | Path, remote_name: str | None = None) -> bool:
        p = Path(path)
        name = remote_name or p.name
        mime = "image/gif" if name.lower().endswith(".gif") else "image/jpeg"
        return self.push_bytes(p.read_bytes(), name, mime)
