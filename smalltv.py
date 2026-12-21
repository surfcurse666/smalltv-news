"""Клиент SmallTV v2.0: прямой RAM-стриминг RGB565 (TCP Turbo :8765 + HTTP fallback), 0 записей во флеш, 0 ребутов."""

from __future__ import annotations

from dataclasses import dataclass
import io
import logging
import socket
import threading
import time
from urllib.parse import urlparse

from PIL import Image, ImageChops
import requests

import config

logger = logging.getLogger("smalltv.client")

TCP_STREAM_PORT = 8765

# Предвычисленные таблицы для сверхбыстрой конвертации RGB888 -> Big-Endian RGB565
_R5 = [(r & 0xF8) << 8 for r in range(256)]
_G6 = [(g & 0xFC) << 3 for g in range(256)]
_B5 = [b >> 3 for b in range(256)]


def pil_to_rgb565(im: Image.Image) -> bytes:
    """Быстрая конвертация PIL RGB изображения (w×h) в big-endian RGB565 через LUT."""
    rgb = im.convert("RGB")
    raw = rgb.tobytes()
    out = bytearray((len(raw) // 3) * 2)
    r5, g6, b5 = _R5, _G6, _B5
    j = 0
    for i in range(0, len(raw), 3):
        v = r5[raw[i]] | g6[raw[i + 1]] | b5[raw[i + 2]]
        out[j] = v >> 8
        out[j + 1] = v & 0xFF
        j += 2
    return bytes(out)


def extract_pil_frames(data: bytes) -> tuple[list[Image.Image], list[float]]:
    """Извлекает кадры 240×240 RGB и их длительности (в секундах) из GIF/JPEG/PNG байтов."""
    frames: list[Image.Image] = []
    durations: list[float] = []
    with Image.open(io.BytesIO(data)) as im:
        n_frames = getattr(im, "n_frames", 1)
        for idx in range(n_frames):
            im.seek(idx)
            dur_ms = int(im.info.get("duration", 180) or 180)
            fr = im.convert("RGB")
            if fr.size != (240, 240):
                fr = fr.resize((240, 240), Image.Resampling.LANCZOS)
            frames.append(fr)
            durations.append(max(0.16, min(2.0, dur_ms / 1000.0)))
    return frames, durations


def compute_delta_rects(prev_im: Image.Image, curr_im: Image.Image) -> list[tuple[int, int, int, int, bytes]]:
    """Находит изменившиеся прямоугольники по 4 горизонтальным полосам (C-уровень Pillow)."""
    rects: list[tuple[int, int, int, int, bytes]] = []
    total_area = 0
    raw_boxes: list[tuple[int, int, int, int]] = []

    for y_band in (0, 60, 120, 180):
        b_prev = prev_im.crop((0, y_band, 240, y_band + 60))
        b_curr = curr_im.crop((0, y_band, 240, y_band + 60))
        bbox = ImageChops.difference(b_prev, b_curr).getbbox()
        if bbox is None:
            continue
        x0, y0, x1, y1 = bbox
        rx, ry, rw, rh = x0, y_band + y0, x1 - x0, y1 - y0
        if rw <= 0 or rh <= 0:
            continue
        raw_boxes.append((rx, ry, rw, rh))
        total_area += rw * rh

    if not raw_boxes:
        return []

    if total_area > int(240 * 240 * 0.70):
        return [(0, 0, 240, 240, pil_to_rgb565(curr_im))]

    for rx, ry, rw, rh in raw_boxes:
        sub = curr_im.crop((rx, ry, rx + rw, ry + rh))
        rects.append((rx, ry, rw, rh, pil_to_rgb565(sub)))
    return rects


@dataclass
class PreparedScene:
    """Предподготовленная в RAM сцена (0% нагрузки на CPU во время воспроизведения анимации)."""
    scene_id: int
    kind: str  # weather | chart | board | pet | news | alert
    preview_bytes: bytes
    preview_mime: str
    label: str
    meta: str
    frames: list[Image.Image]
    durations: list[float]
    frame0_565: bytes
    # step_deltas[i] переводит кадр i -> (i + 1) % N
    step_deltas: list[list[tuple[int, int, int, int, bytes]]]
    loop: bool = True


_SCENE_SEQ = 0
_SCENE_LOCK = threading.Lock()


def build_prepared_scene(
    kind: str,
    media_bytes: bytes,
    mime: str,
    label: str,
    meta: str,
    loop: bool = True,
    pil_frames: list[Image.Image] | None = None,
    durations: list[float] | None = None,
) -> PreparedScene:
    """Создаёт готовую для стриминга сцену с предрассчитанными дельта-прямоугольниками RGB565."""
    global _SCENE_SEQ
    with _SCENE_LOCK:
        _SCENE_SEQ += 1
        sid = _SCENE_SEQ

    if pil_frames is None or durations is None:
        pil_frames, durations = extract_pil_frames(media_bytes)
    if not pil_frames:
        blank = Image.new("RGB", (240, 240), (8, 12, 22))
        pil_frames = [blank]
        durations = [1.0]

    frame0_565 = pil_to_rgb565(pil_frames[0])
    step_deltas: list[list[tuple[int, int, int, int, bytes]]] = []
    n = len(pil_frames)
    if n > 1:
        for i in range(n):
            nxt = (i + 1) % n
            if not loop and i == n - 1:
                step_deltas.append([])
            else:
                step_deltas.append(compute_delta_rects(pil_frames[i], pil_frames[nxt]))

    return PreparedScene(
        scene_id=sid,
        kind=kind,
        preview_bytes=media_bytes,
        preview_mime=mime,
        label=label,
        meta=meta,
        frames=pil_frames,
        durations=durations,
        frame0_565=frame0_565,
        step_deltas=step_deltas,
        loop=loop,
    )


class SmallTVClient:
    """Потокобезопасный клиент: TCP Turbo (:8765) -> HTTP RGB565 -> Stock HTTP."""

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
        self.session.trust_env = False
        self.session.headers.update({"Connection": "close"})

        self._lock = threading.Lock()
        self._sock: socket.socket | None = None
        self._tcp_supported: bool = True
        self._tcp_retry_after: float = 0.0
        self._last_shown: str | None = None
        self.transport_mode: str = "idle"  # tcp_turbo | http_rgb565 | stock_http | offline

    def _host(self) -> str:
        parsed = urlparse(self.base_url if "://" in self.base_url else f"http://{self.base_url}")
        return parsed.hostname or "192.168.0.126"

    def configure(
        self,
        base_url: str | None = None,
        firmware_type: str | None = None,
        api_token: str | None = None,
    ) -> None:
        with self._lock:
            self._close_tcp_unlocked()
            if base_url:
                self.base_url = base_url.rstrip("/")
            if firmware_type in ("open", "stock"):
                self.firmware_type = firmware_type
            if api_token is not None:
                self.api_token = api_token
            self._tcp_supported = True
            self._tcp_retry_after = 0.0
            self._last_shown = None

    def set_base_url(self, base_url: str) -> None:
        self.configure(base_url=base_url)

    def _auth_headers(self) -> dict[str, str]:
        if self.firmware_type == "open" and self.api_token:
            return {"Authorization": f"Bearer {self.api_token}"}
        return {}

    # -------------------- TCP Turbo Stream (:8765) --------------------

    def _close_tcp_unlocked(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
            self._sock = None

    def _ensure_tcp_unlocked(self) -> socket.socket | None:
        if self.firmware_type != "open":
            return None
        if self._sock is not None:
            return self._sock
        now = time.monotonic()
        if not self._tcp_supported and now < self._tcp_retry_after:
            return None

        host = self._host()
        tok = (self.api_token or config.DEFAULT_API_TOKEN).encode("utf-8")[:128]
        if not tok:
            return None

        sock: socket.socket | None = None
        try:
            sock = socket.create_connection((host, TCP_STREAM_PORT), timeout=1.8)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(3.0)
            sock.sendall(b"GMA" + bytes([len(tok)]) + tok)
            ack = sock.recv(1)
            if ack != b"K":
                sock.close()
                self._tcp_supported = False
                self._tcp_retry_after = now + 25.0
                return None
            self._sock = sock
            self._tcp_supported = True
            self.transport_mode = "tcp_turbo"
            return sock
        except OSError:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
            self._tcp_supported = False
            self._tcp_retry_after = now + 15.0
            return None

    def _tcp_send_rect_unlocked(self, x: int, y: int, w: int, h: int, rgb565: bytes) -> bool:
        sock = self._ensure_tcp_unlocked()
        if sock is None:
            return False
        w_enc = 0 if w == 240 else w
        h_enc = 0 if h == 240 else h
        pkt = b"GMR" + bytes([x & 0xFF, y & 0xFF, w_enc & 0xFF, h_enc & 0xFF]) + rgb565
        try:
            sock.sendall(pkt)
            if sock.recv(1) == b"K":
                self.transport_mode = "tcp_turbo"
                return True
        except OSError:
            pass

        self._close_tcp_unlocked()
        self._tcp_supported = True
        sock = self._ensure_tcp_unlocked()
        if sock is None:
            return False
        try:
            sock.sendall(pkt)
            if sock.recv(1) == b"K":
                self.transport_mode = "tcp_turbo"
                return True
        except OSError:
            self._close_tcp_unlocked()
        return False

    def _http_stream_rgb565_unlocked(self, rgb565: bytes) -> bool:
        try:
            resp = self.session.post(
                f"{self.base_url}/api/v1/display/rgb565",
                headers=self._auth_headers(),
                files={"file": ("frame.rgb565", rgb565, "application/octet-stream")},
                timeout=(2.5, 6.0),
            )
            if resp.status_code == 200:
                self.transport_mode = "http_rgb565"
                return True
            return False
        except requests.RequestException:
            return False

    # -------------------- Pre-baked Scene Streaming --------------------

    def push_full_rgb565(self, rgb565: bytes, fallback_media: bytes | None = None, filename: str = "live.jpg") -> bool:
        """Отправляет полный кадр 240×240 RGB565 (115 200 байт) напрямую в экран."""
        with self._lock:
            if self.firmware_type != "open":
                if fallback_media is None:
                    return False
                mime = "image/gif" if filename.endswith(".gif") else "image/jpeg"
                return self._push_stock_unlocked(fallback_media, filename, mime)

            if self._tcp_send_rect_unlocked(0, 0, 240, 240, rgb565):
                return True
            if self._http_stream_rgb565_unlocked(rgb565):
                return True
            self.transport_mode = "offline"
            return False

    def push_delta_rects(self, rects: list[tuple[int, int, int, int, bytes]], full_fallback_565: bytes) -> bool:
        """Отправляет список изменившихся прямоугольников одного шага анимации."""
        if not rects:
            return True
        with self._lock:
            if self.firmware_type != "open":
                return True
            # Если есть TCP Turbo — отправляем только маленькие дельта-прямоугольники (~90 мс!)
            if self._ensure_tcp_unlocked() is not None:
                for rx, ry, rw, rh, payload in rects:
                    if not self._tcp_send_rect_unlocked(rx, ry, rw, rh, payload):
                        return False
                return True
            # На HTTP fallback без TCP Turbo отправляем полный кадр
            if self._http_stream_rgb565_unlocked(full_fallback_565):
                return True
            self.transport_mode = "offline"
            return False

    def push_pil_frame(self, frame: Image.Image, force_full: bool = True) -> bool:
        rgb565 = pil_to_rgb565(frame.resize((240, 240), Image.Resampling.LANCZOS) if frame.size != (240, 240) else frame)
        return self.push_full_rgb565(rgb565)

    # -------------------- Telemetry, Brightness & Cleanup --------------------

    def check_connection(self) -> bool:
        with self._lock:
            if self.firmware_type == "open":
                sock = self._ensure_tcp_unlocked()
                if sock is not None:
                    try:
                        sock.sendall(b"GMP")
                        if sock.recv(1) == b"K":
                            return True
                    except OSError:
                        self._close_tcp_unlocked()
                try:
                    resp = self.session.get(
                        f"{self.base_url}/api/v1/token/check",
                        headers=self._auth_headers(),
                        timeout=(2.0, 3.5),
                    )
                    return resp.status_code == 200
                except requests.RequestException:
                    self.transport_mode = "offline"
                    return False

            try:
                resp = self.session.get(f"{self.base_url}/", timeout=(2.0, 3.5))
                return resp.ok
            except requests.RequestException:
                self.transport_mode = "offline"
                return False

    def get_free_space(self) -> dict | None:
        with self._lock:
            try:
                if self.firmware_type == "open":
                    resp = self.session.get(
                        f"{self.base_url}/api/v1/system/space",
                        headers=self._auth_headers(),
                        timeout=(2.0, 3.5),
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        if data.get("tcp_stream_port") == TCP_STREAM_PORT:
                            self._tcp_supported = True
                        return data
                    return None

                resp = self.session.get(f"{self.base_url}/space.json", timeout=(2.0, 3.5))
                return resp.json() if resp.ok else None
            except Exception:
                return None

    def set_brightness(self, value: int) -> bool:
        brt = max(5, min(100, int(value)))
        with self._lock:
            if self.firmware_type == "open":
                sock = self._ensure_tcp_unlocked()
                if sock is not None:
                    try:
                        sock.sendall(b"GMB" + bytes([brt]))
                        if sock.recv(1) == b"K":
                            logger.info("Яркость экрана (TCP Turbo): %d%%", brt)
                            return True
                    except OSError:
                        self._close_tcp_unlocked()
                try:
                    resp = self.session.post(
                        f"{self.base_url}/api/v1/display/brightness",
                        headers=self._auth_headers(),
                        json={"brightness": brt},
                        timeout=(2.0, 4.0),
                    )
                    if resp.ok:
                        logger.info("Яркость экрана (Open Firmware): %d%%", brt)
                        return True
                except requests.RequestException:
                    pass
                return False

            try:
                resp = self.session.get(
                    f"{self.base_url}/set",
                    params={"brt": str(brt)},
                    timeout=(2.0, 4.0),
                )
                return resp.ok
            except requests.RequestException:
                return False

    def cleanup_open_gifs(self) -> int:
        """Удаляет старые GIF из флеш-памяти кубика, освобождая место и предотвращая запуск AnimatedGIF."""
        if self.firmware_type != "open":
            return 0
        removed = 0
        with self._lock:
            headers = self._auth_headers()
            try:
                self.session.post(f"{self.base_url}/api/v1/gif/stop", headers=headers, timeout=2.5)
            except requests.RequestException:
                pass
            for name in ("news.gif", "weather.gif", "pet.gif", "moex.gif", "board.gif", "alert.gif"):
                try:
                    r = self.session.delete(
                        f"{self.base_url}/api/v1/gif",
                        headers=headers,
                        json={"name": name},
                        timeout=2.5,
                    )
                    if r.status_code == 200:
                        removed += 1
                except requests.RequestException:
                    pass
        if removed:
            logger.info("Очищено старых GIF из флеша кубика: %d шт.", removed)
        return removed

    # -------------------- Stock Firmware Compatibility --------------------

    def _push_stock_unlocked(self, data: bytes, filename: str, mime_type: str) -> bool:
        try:
            if config.SEND_THEME_BEFORE_IMG:
                r_app = self.session.get(f"{self.base_url}/app.json", timeout=3.0)
                if r_app.ok and int(r_app.json().get("theme", -1)) != config.PHOTO_THEME_ID:
                    self.session.get(f"{self.base_url}/set", params={"theme": str(config.PHOTO_THEME_ID)}, timeout=3.0)
                    time.sleep(0.3)

            if self._last_shown == filename:
                fb = config.DEVICE_CHART_FILENAME if filename != config.DEVICE_CHART_FILENAME else config.DEVICE_BOARD_FILENAME
                self.session.get(f"{self.base_url}/set", params={"img": f"/image/{fb}"}, timeout=3.0)
                time.sleep(0.25)

            self.session.get(f"{self.base_url}/delete", params={"file": f"/image/{filename}"}, timeout=3.0)
            time.sleep(0.25)

            up = self.session.post(
                f"{self.base_url}/doUpload",
                params={"dir": "/image/"},
                files={"file": (filename, data, mime_type)},
                timeout=(3.0, 15.0),
            )
            up.raise_for_status()
            time.sleep(0.3)
            sh = self.session.get(f"{self.base_url}/set", params={"img": f"/image/{filename}"}, timeout=3.0)
            sh.raise_for_status()
            self._last_shown = filename
            self.transport_mode = "stock_http"
            return True
        except requests.RequestException as exc:
            logger.warning("Stock SmallTV ошибка (%s): %s", filename, exc)
            self.transport_mode = "offline"
            return False

    def push_bytes(self, data: bytes, filename: str, mime_type: str) -> bool:
        if self.firmware_type == "open":
            frames, _ = extract_pil_frames(data)
            return self.push_pil_frame(frames[0], force_full=True) if frames else False
        with self._lock:
            return self._push_stock_unlocked(data, filename, mime_type)
