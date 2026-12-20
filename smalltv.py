"""Потокобезопасный клиент для GeekMagic-Open-Firmware (RGB565 без износа флеша + GIF) и стока Ultra-V9.0.54."""

from __future__ import annotations

import io
import logging
from pathlib import Path
import threading
import time
from PIL import Image
import requests

import config
from renderer import image_bytes_to_rgb565

logger = logging.getLogger(__name__)


class SmallTVClient:
    def __init__(
        self,
        base_url: str = config.DEVICE_URL,
        firmware_type: str = config.DEFAULT_FIRMWARE_TYPE,
        api_token: str = config.DEFAULT_API_TOKEN,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.firmware_type = firmware_type if firmware_type in ("open", "stock") else "open"
        self.api_token = api_token
        self.session = requests.Session()
        # Локальный IP устройства всегда открываем напрямую, минуя прокси/VPN.
        # Connection: close критично для ESP8266 — иначе keep-alive сокеты забивают веб-сервер кубика.
        self.session.trust_env = False
        self.session.headers.update({"Connection": "close"})
        self._lock = threading.Lock()
        self._last_shown: str | None = None

    def configure(self, base_url: str | None = None, firmware_type: str | None = None, api_token: str | None = None) -> None:
        with self._lock:
            if base_url:
                self.base_url = base_url.rstrip("/")
            if firmware_type in ("open", "stock"):
                self.firmware_type = firmware_type
            if api_token is not None:
                self.api_token = api_token
            self._last_shown = None

    def set_base_url(self, base_url: str) -> None:
        self.configure(base_url=base_url)

    def _auth_headers(self) -> dict[str, str]:
        if self.firmware_type == "open" and self.api_token:
            return {"Authorization": f"Bearer {self.api_token}"}
        return {}

    def check_connection(self) -> bool:
        """Проверяет доступность кубика (для Open Firmware также проверяет токен)."""
        with self._lock:
            try:
                if self.firmware_type == "open":
                    resp = self.session.get(
                        f"{self.base_url}/api/v1/token/check",
                        headers=self._auth_headers(),
                        timeout=config.HTTP_TIMEOUT,
                    )
                    if resp.status_code == 401:
                        logger.error("Open Firmware: неверный API-токен на %s", self.base_url)
                        return False
                    resp.raise_for_status()
                    logger.info("GeekMagic Open Firmware доступен (%s, токен OK)", self.base_url)
                    return True

                resp = self.session.get(f"{self.base_url}/", timeout=config.HTTP_TIMEOUT)
                resp.raise_for_status()
                logger.info("SmallTV-Ultra (сток) доступен (%s, HTTP %s)", self.base_url, resp.status_code)
                return True
            except requests.RequestException as exc:
                logger.error("Не удалось подключиться к %s: %s", self.base_url, exc)
                return False

    def get_free_space(self) -> dict | None:
        with self._lock:
            try:
                if self.firmware_type == "open":
                    resp = self.session.get(
                        f"{self.base_url}/api/v1/system/space",
                        headers=self._auth_headers(),
                        timeout=config.HTTP_TIMEOUT,
                    )
                    if resp.status_code == 200:
                        return resp.json()
                    # Запасная проверка доступности для базовой Open Firmware
                    chk = self.session.get(
                        f"{self.base_url}/api/v1/token/check",
                        headers=self._auth_headers(),
                        timeout=config.HTTP_TIMEOUT,
                    )
                    return {"total": 2048000, "free": 1500000} if chk.ok else None

                resp = self.session.get(f"{self.base_url}/space.json", timeout=config.HTTP_TIMEOUT)
                resp.raise_for_status()
                return resp.json()
            except Exception:
                return None

    def set_brightness(self, value: int) -> bool:
        brt = max(5, min(100, int(value)))
        with self._lock:
            try:
                if self.firmware_type == "open":
                    resp = self.session.post(
                        f"{self.base_url}/api/v1/display/brightness",
                        headers=self._auth_headers(),
                        json={"brightness": brt},
                        timeout=config.HTTP_TIMEOUT,
                    )
                    if resp.status_code == 404:
                        return False
                    resp.raise_for_status()
                    logger.info("Яркость экрана (Open Firmware): %d%%", brt)
                    return True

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

    # -------------------- Open Firmware (RGB565 RAM + GIF API) --------------------

    def _open_stream_rgb565_unlocked(self, image_bytes: bytes) -> bool:
        """Стримит 240x240 RGB565 прямо в SPI ST7789 (0 записей во флеш, ~0.3 сек)."""
        try:
            rgb565 = image_bytes_to_rgb565(image_bytes)
            resp = self.session.post(
                f"{self.base_url}/api/v1/display/rgb565",
                headers=self._auth_headers(),
                files={"file": ("frame.rgb565", rgb565, "application/octet-stream")},
                timeout=config.UPLOAD_TIMEOUT,
            )
            if resp.status_code == 404:
                return False
            resp.raise_for_status()
            self._last_shown = "rgb565"
            logger.info("Потоковый кадр RGB565 отправлен в ОЗУ (0 записей во флеш)")
            return True
        except requests.RequestException as exc:
            logger.warning("Ошибка RGB565 стрима: %s", exc)
            return False

    def _open_push_gif_unlocked(self, data: bytes, filename: str, retries: int = 2) -> bool:
        headers = self._auth_headers()
        gif_name = filename if filename.lower().endswith(".gif") else f"{Path(filename).stem}.gif"

        for attempt in range(1, retries + 1):
            try:
                # Останавливаем текущий GIF и удаляем старый файл перед загрузкой
                self.session.post(f"{self.base_url}/api/v1/gif/stop", headers=headers, timeout=config.HTTP_TIMEOUT)
                self.session.delete(
                    f"{self.base_url}/api/v1/gif",
                    headers=headers,
                    json={"name": gif_name},
                    timeout=config.HTTP_TIMEOUT,
                )
                time.sleep(0.25)

                up = self.session.post(
                    f"{self.base_url}/api/v1/gif",
                    headers=headers,
                    files={"file": (gif_name, data, "image/gif")},
                    timeout=config.UPLOAD_TIMEOUT,
                )
                up.raise_for_status()
                logger.info("Загружен %s (%.1f КБ) [Open Firmware]", gif_name, len(data) / 1024)

                time.sleep(0.25)
                play = self.session.post(
                    f"{self.base_url}/api/v1/gif/play",
                    headers=headers,
                    json={"name": gif_name},
                    timeout=config.HTTP_TIMEOUT,
                )
                play.raise_for_status()
                self._last_shown = gif_name
                logger.info("Запущен GIF %s [Open Firmware]", gif_name)
                return True
            except requests.RequestException as exc:
                logger.warning("Попытка %d/%d Open Firmware GIF %s не удалась: %s", attempt, retries, gif_name, exc)
                time.sleep(1.0)
        return False

    def _open_show_gif_unlocked(self, filename: str) -> bool:
        gif_name = filename if filename.lower().endswith(".gif") else f"{Path(filename).stem}.gif"
        try:
            resp = self.session.post(
                f"{self.base_url}/api/v1/gif/play",
                headers=self._auth_headers(),
                json={"name": gif_name},
                timeout=config.HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            self._last_shown = gif_name
            return True
        except requests.RequestException as exc:
            logger.error("Ошибка показа GIF %s [Open Firmware]: %s", gif_name, exc)
            return False

    # -------------------- Stock Firmware (Ultra-V9.0.54) --------------------

    def _get_current_theme_unlocked(self) -> int | None:
        try:
            resp = self.session.get(f"{self.base_url}/app.json", timeout=config.HTTP_TIMEOUT)
            resp.raise_for_status()
            return int(resp.json().get("theme"))
        except Exception:
            return None

    def _set_theme_unlocked(self, theme_id: int) -> bool:
        try:
            resp = self.session.get(
                f"{self.base_url}/set",
                params={"theme": str(theme_id)},
                timeout=config.HTTP_TIMEOUT,
            )
            resp.raise_for_status()
            return True
        except requests.RequestException:
            return False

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

    def _show_stock_unlocked(self, filename: str, ensure_theme: bool = True) -> bool:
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

    def _upload_stock_unlocked(self, data: bytes, filename: str, mime_type: str, retries: int = 2) -> bool:
        url = f"{self.base_url}/doUpload"
        for attempt in range(1, retries + 1):
            if self._last_shown == filename:
                fallback = (
                    config.DEVICE_CHART_FILENAME
                    if filename != config.DEVICE_CHART_FILENAME
                    else config.DEVICE_BOARD_FILENAME
                )
                self._show_stock_unlocked(fallback, ensure_theme=False)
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
                logger.warning("Попытка %d/%d загрузки %s не удалась: %s", attempt, retries, filename, exc)
                time.sleep(1.5)
        logger.error("Не удалось загрузить %s на SmallTV после %d попыток", filename, retries)
        return False

    # -------------------- Public unified API --------------------

    def show_image(self, filename: str, ensure_theme: bool = True) -> bool:
        with self._lock:
            if self.firmware_type == "open":
                return self._open_show_gif_unlocked(filename)
            return self._show_stock_unlocked(filename, ensure_theme=ensure_theme)

    def push_bytes(self, data: bytes, filename: str, mime_type: str) -> bool:
        """Отправляет кадр или GIF на экран (для Open Firmware статика идёт напрямую в ОЗУ без износа флеша)."""
        with self._lock:
            if self.firmware_type == "open":
                if mime_type == "image/gif" or filename.lower().endswith(".gif"):
                    return self._open_push_gif_unlocked(data, filename)
                # Пробуем быстрый RGB565-стрим прямо в SPI (0 записей во флеш!)
                if self._open_stream_rgb565_unlocked(data):
                    return True
                # Запасной вариант, если на кубике ещё стоит базовая Open Firmware без /rgb565:
                with Image.open(io.BytesIO(data)) as im:
                    buf = io.BytesIO()
                    im.convert("RGB").quantize(colors=128).save(buf, format="GIF", optimize=True)
                return self._open_push_gif_unlocked(buf.getvalue(), f"{Path(filename).stem}.gif")

            if not self._upload_stock_unlocked(data, filename, mime_type):
                return False
            time.sleep(0.5)
            return self._show_stock_unlocked(filename)

    def push_file(self, path: str | Path, remote_name: str | None = None) -> bool:
        p = Path(path)
        name = remote_name or p.name
        mime = "image/gif" if name.lower().endswith(".gif") else "image/jpeg"
        return self.push_bytes(p.read_bytes(), name, mime)
