"""Ядро приложения SmallTV v2.0: раздельные потоки данных и RAM-стриминга без блокировок и без износа флеша."""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime
import logging
import queue
import sys
import threading
import time
import webbrowser

import config
from i18n import tr, tr_mood
from moex import fetch_market_board, fetch_moex_chart, mock_market_board, mock_moex_chart
from news import fetch_next_news, mock_news_item, test_single_feed
from paths import app_dir
from pet import MarketPet
from renderer import (
    composite_toast_overlay,
    render_alert_jpg,
    render_board_jpg,
    render_moex_jpg,
    render_news_gif,
    render_pet_gif,
    render_radar_gif,
    render_weather_gif,
)
from settings_store import SettingsStore
from smalltv import PreparedScene, SmallTVClient, build_prepared_scene, pil_to_rgb565
from weather import fetch_weather, mock_weather
from web_ui import start_web_server

OUTPUT_DIR = app_dir() / "output"
LOG_RING: deque[str] = deque(maxlen=50)


class RingLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        LOG_RING.appendleft(self.format(record))


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
_ring_handler = RingLogHandler()
_ring_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", datefmt="%H:%M:%S"))
logging.getLogger().addHandler(_ring_handler)

logger = logging.getLogger("smalltv")


def _in_night_hours(hour: int, start_h: int, end_h: int) -> bool:
    if start_h == end_h:
        return False
    if start_h < end_h:
        return start_h <= hour < end_h
    return hour >= start_h or hour < end_h


class AppController:
    """Асинхронный контроллер v2.0:
    - Поток данных (_data_loop): скачивает погоду/биржи/новости и готовит RGB565 сцены в RAM.
    - Поток экрана (_stream_loop): мгновенно стримит активную сцену и её кадры в RAM кубика (0 записей во флеш!).
    """

    def __init__(self, client: SmallTVClient | None = None) -> None:
        self.settings = SettingsStore()
        self.client = client or SmallTVClient(
            base_url=str(self.settings.get("device_url", config.DEVICE_URL)),
            firmware_type=str(self.settings.get("firmware_type", config.DEFAULT_FIRMWARE_TYPE)),
            api_token=str(self.settings.get("api_token", config.DEFAULT_API_TOKEN)),
        )
        self.pet = MarketPet(default_name=str(self.settings.get("pet_name", config.PET_NAME)))

        self._cmd_queue: queue.Queue[tuple[str, dict]] = queue.Queue()
        self._data_wakeup = threading.Event()
        self._stream_wakeup = threading.Event()
        self._stop_event = threading.Event()
        self._state_lock = threading.Lock()

        # Кэш готовых сцен по типам: weather | chart | board | pet | news | alert
        self._scenes: dict[str, PreparedScene] = {}
        self._active_scene: PreparedScene | None = None
        self._preview_version: int = 0

        self._online: bool = False
        self._space: dict | None = None
        self._market_info: dict | None = None
        self._frames_streamed: int = 0
        self._last_pushed_brt: int | None = None
        self._pending_brt: int | None = None

        self._next_news_at: float = time.monotonic()
        self._next_carousel_at: float = time.monotonic()
        self._carousel_idx: int = 0
        self._hold_override_until: float = 0.0
        self._status_checked_at: float = 0.0
        self._last_alert_key: tuple[str, str] | None = None
        self._last_alert_at: float = 0.0
        self._cleaned_old_gifs: bool = False
        self._window_show_cb = None
        self._pet_logs: deque[str] = deque(maxlen=25)
        self._step_started_at: float = time.monotonic()
        self._step_total_sec: float = 240.0

        self._stream_thread: threading.Thread | None = None

    def set_window_show_callback(self, cb) -> None:
        self._window_show_cb = cb

    def request_show_window(self) -> bool:
        if self._window_show_cb is not None:
            try:
                self._window_show_cb()
                return True
            except Exception:
                return False
        return False

    def stop(self) -> None:
        self._stop_event.set()
        self._data_wakeup.set()
        self._stream_wakeup.set()

    # -------------------- Scene Activation & Preview --------------------

    def _activate_scene(self, scene: PreparedScene, hold_sec: int = 0) -> None:
        with self._state_lock:
            self._scenes[scene.kind] = scene
            self._active_scene = scene
            self._preview_version += 1
            if hold_sec > 0:
                self._hold_override_until = time.monotonic() + hold_sec
        self._stream_wakeup.set()

    def _store_scene(self, scene: PreparedScene, activate_if_kind: str | None = None) -> None:
        activated = False
        with self._state_lock:
            prev = self._scenes.get(scene.kind)
            self._scenes[scene.kind] = scene
            if self._active_scene is None or (activate_if_kind and scene.kind == activate_if_kind):
                self._active_scene = scene
                self._preview_version += 1
                activated = True
            elif self._active_scene is not None and prev is not None and self._active_scene.scene_id == prev.scene_id:
                self._active_scene = scene
                self._preview_version += 1
                activated = True
        if activated:
            self._stream_wakeup.set()

    def get_preview(self) -> tuple[bytes, str]:
        with self._state_lock:
            if self._active_scene is not None:
                return self._active_scene.preview_bytes, self._active_scene.preview_mime
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        data = render_alert_jpg("SmallTV-Ultra", tr(ui_lang, "lbl_waiting"), "blue", ui_lang=ui_lang)
        return data, "image/jpeg"

    def get_preview_by_kind(self, kind: str) -> tuple[bytes, str]:
        with self._state_lock:
            sc = self._scenes.get(kind)
            if sc is not None:
                return sc.preview_bytes, sc.preview_mime
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        data = render_alert_jpg(kind.upper(), tr(ui_lang, "lbl_waiting"), "blue", ui_lang=ui_lang)
        return data, "image/jpeg"

    def render_alert_preview_bytes(self, title: str, body: str, color: str = "blue", overlay: bool = True) -> bytes:
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        if overlay:
            with self._state_lock:
                act = self._active_scene
            if act is not None and act.frames:
                return composite_toast_overlay(act.frames[0], title, body, color, ui_lang=ui_lang)
        return render_alert_jpg(title, body, color, ui_lang=ui_lang)

    def _active_carousel_steps(self) -> list[str]:
        s = self.settings.get_all()
        order = s.get("carousel_order") or ["weather", "radar", "chart", "board", "pet", "news"]
        disabled = set(s.get("carousel_disabled") or [])
        steps = [k for k in order if k not in disabled]
        return steps or ["weather", "radar"]

    # -------------------- Settings & Instant UI Actions --------------------

    def _target_kind_for_mode(self, mode: str) -> str | None:
        if mode == "weather":
            return "weather"
        if mode == "radar":
            return "radar"
        if mode == "board":
            return "board"
        if mode == "pet":
            return "pet"
        if mode == "news_moex":
            return "chart"
        if mode == "carousel":
            steps = self._active_carousel_steps()
            return steps[self._carousel_idx % len(steps)]
        return None

    def update_settings(self, patch: dict) -> dict:
        prev_ticker = self.settings.get("ticker")
        prev_mode = self.settings.get("mode")
        prev_url = self.settings.get("device_url")
        prev_fw = self.settings.get("firmware_type")
        prev_tok = self.settings.get("api_token")
        prev_city = self.settings.get("weather_city")
        prev_lang = self.settings.get("ui_lang")
        updated = self.settings.update(patch)

        if (
            updated.get("device_url") != prev_url
            or updated.get("firmware_type") != prev_fw
            or updated.get("api_token") != prev_tok
        ):
            self.client.configure(
                base_url=str(updated["device_url"]),
                firmware_type=str(updated.get("firmware_type", config.DEFAULT_FIRMWARE_TYPE)),
                api_token=str(updated.get("api_token", config.DEFAULT_API_TOKEN)),
            )
            self._status_checked_at = 0.0
            self._stream_wakeup.set()

        if updated.get("weather_city") != prev_city:
            self._cmd_queue.put(("refresh_weather", {"activate": updated.get("mode") == "weather"}))
            self._cmd_queue.put(("refresh_radar", {"activate": updated.get("mode") == "radar"}))

        if updated.get("ticker") != prev_ticker:
            self._market_info = None
            self._last_alert_key = None
            self._cmd_queue.put(("refresh_chart", {"activate": updated.get("mode") == "news_moex"}))
            if updated.get("mode") == "pet":
                self._cmd_queue.put(("refresh_pet", {"activate": True}))

        if patch.get("board_preset"):
            self._cmd_queue.put(("refresh_board", {"activate": updated.get("mode") == "board"}))

        if updated.get("ui_lang") != prev_lang:
            self._cmd_queue.put(("refresh_all", {}))

        if patch.get("pet_character") or patch.get("pet_speed"):
            self._cmd_queue.put(("refresh_pet", {"activate": updated.get("mode") == "pet"}))

        new_mode = str(updated.get("mode", "news_moex"))
        if new_mode != prev_mode:
            self._hold_override_until = 0.0
            if new_mode == "news_moex":
                self._next_news_at = time.monotonic() + int(updated.get("news_interval_min", 15)) * 60
            elif new_mode == "carousel":
                self._carousel_idx = 0
                self._next_carousel_at = time.monotonic()

            target = self._target_kind_for_mode(new_mode)
            if target:
                # Если сцена уже в кэше — переключаем экран МГНОВЕННО (< 0.35 с)!
                with self._state_lock:
                    cached = self._scenes.get(target)
                if cached is not None:
                    self._activate_scene(cached)
                self._cmd_queue.put((f"show_{target}", {"hold": 0}))
            elif new_mode == "pause":
                self._stream_wakeup.set()

        self._data_wakeup.set()
        return updated

    def enqueue_action(self, action: str) -> str:
        s = self.settings.get_all()
        ui_lang = str(s.get("ui_lang", "ru"))
        ticker_title = str(s.get("ticker_title", s.get("ticker", "IMOEX")))
        city = str(s.get("weather_city", config.DEFAULT_WEATHER_CITY))

        if action == "cleanup_flash":
            self._cmd_queue.put(("cleanup_flash", {}))
            self._data_wakeup.set()
            return "Очистка старых GIF запущена…" if ui_lang == "ru" else "Cleaning legacy GIFs…"

        action_to_kind = {
            "show_news": ("news", "act_news", int(s.get("news_display_sec", 25))),
            "show_weather": ("weather", "act_weather", 45),
            "show_radar": ("radar", "act_radar", 45),
            "show_chart": ("chart", "act_chart", 45),
            "show_board": ("board", "act_board", 45),
            "show_pet": ("pet", "act_pet", 45),
        }
        if action not in action_to_kind:
            return tr(ui_lang, "act_unknown")

        kind, tr_key, hold = action_to_kind[action]
        # Для не-новостей показываем закэшированный кадр мгновенно, параллельно обновляя данные
        if kind != "news":
            with self._state_lock:
                cached = self._scenes.get(kind)
            if cached is not None:
                self._activate_scene(cached, hold_sec=hold)

        self._cmd_queue.put((action, {"hold": hold}))
        self._data_wakeup.set()
        return tr(ui_lang, tr_key).format(ticker=ticker_title, city=city)

    def enqueue_alert(self, title: str, body: str, color: str, overlay: bool = False) -> str:
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        jpg_bytes = self.render_alert_preview_bytes(title, body, color, overlay=overlay)
        scene = build_prepared_scene(
            kind="alert",
            media_bytes=jpg_bytes,
            mime="image/jpeg",
            label=tr(ui_lang, "lbl_alert"),
            meta=title[:40] or tr(ui_lang, "lbl_alert"),
            loop=False,
        )
        self._activate_scene(scene, hold_sec=30)
        return tr(ui_lang, "act_alert")

    def test_source(self, source: str) -> dict:
        """Живая проверка источника данных из вкладки «Источники» с замером времени отклика."""
        s = self.settings.get_all()
        ui_lang = str(s.get("ui_lang", "ru"))
        t0 = time.perf_counter()
        try:
            if source == "weather":
                city = str(s.get("weather_city", config.DEFAULT_WEATHER_CITY)).strip() or config.DEFAULT_WEATHER_CITY
                w = fetch_weather(city, ui_lang=ui_lang)
                ms = int((time.perf_counter() - t0) * 1000)
                if not w:
                    return {"ok": False, "ms": ms, "detail": f"Город «{city}» не найден"}
                return {
                    "ok": True,
                    "ms": ms,
                    "detail": f"{w.city}: {w.temp_c:+.1f}°C ({w.condition_text}), ветер {w.wind_ms:.1f} м/с, AQI {w.aqi or '—'}, день {w.sunrise}–{w.sunset}",
                }
            if source == "market":
                ch = fetch_moex_chart(
                    s["ticker"], s["ticker_title"], s["ticker_type"],
                    source=s.get("ticker_source"), exchange=s.get("ticker_exchange"),
                )
                ms = int((time.perf_counter() - t0) * 1000)
                if not ch:
                    return {"ok": False, "ms": ms, "detail": f"Нет котировок для {s['ticker']}"}
                self._record_market(ch)
                return {
                    "ok": True,
                    "ms": ms,
                    "detail": f"{ch.title} ({ch.exchange}): {ch.last_price:.2f} ({ch.change_pct:+.2f}%), точек: {len(ch.points)}",
                }
            if source == "news":
                inc = str(s.get("news_include", ""))
                exc = str(s.get("news_exclude", ""))
                item = fetch_next_news(
                    mark_seen=False,
                    lang=str(s.get("news_lang", "ru")),
                    include_keywords=inc,
                    exclude_keywords=exc,
                    disabled_feeds=s.get("news_disabled_feeds") or [],
                    custom_feeds=s.get("news_custom_feeds") or [],
                )
                ms = int((time.perf_counter() - t0) * 1000)
                if not item:
                    return {"ok": False, "ms": ms, "detail": "Нет новостей (проверьте включённые источники и фильтры)"}
                return {
                    "ok": True,
                    "ms": ms,
                    "detail": f"[{item.source}] {item.title[:68]}",
                }
            return {"ok": False, "ms": 0, "detail": "Неизвестный источник"}
        except Exception as exc:
            return {"ok": False, "ms": int((time.perf_counter() - t0) * 1000), "detail": str(exc)[:100]}

    def test_custom_feed(self, name: str, url: str, lang: str = "ru") -> dict:
        return test_single_feed(name, url, lang=lang)

    def pet_interact(self, action: str) -> dict:
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        snap = self.pet.apply_action(action)
        snap["mood_label"] = tr_mood(snap.get("mood", "neutral"), ui_lang)
        ts = datetime.now().strftime("%H:%M:%S")
        action_ru = {"feed": "Покормили (+XP)", "play": "Поиграли (+XP)", "pet": "Погладили (+XP)", "sleep": "Сон / Пробуждение"}.get(action, action)
        self._pet_logs.appendleft(f"{ts} • {action_ru} -> LV {snap['level']} ({snap['mood_label']})")
        activate = self.settings.get("mode") in ("pet", "carousel") or (
            self._active_scene is not None and self._active_scene.kind == "pet"
        )
        self._cmd_queue.put(("refresh_pet", {"activate": activate}))
        self._data_wakeup.set()
        return snap

    def apply_brightness(self, value: int, night_mode: bool | None = None) -> bool:
        val = max(5, min(100, int(value)))
        patch: dict = {"brightness": val, "day_brightness": val}
        if night_mode is not None:
            patch["night_mode"] = bool(night_mode)
        self.settings.update(patch)
        self._pending_brt = val
        self._stream_wakeup.set()
        return True

    # -------------------- Scene Builders (Run in Data Thread) --------------------

    def _record_market(self, chart) -> None:
        if not chart:
            return
        active_ticker = str(self.settings.get("ticker", config.MOEX_TICKER)).upper()
        if chart.ticker.upper() == active_ticker or self._market_info is None:
            self._market_info = {
                "ticker": chart.ticker,
                "title": chart.title,
                "exchange": getattr(chart, "exchange", "MOEX"),
                "last": round(chart.last_price, 2),
                "pct": round(chart.change_pct, 2),
                "speed": round(getattr(chart, "speed_pct_per_hour", 0.0), 2),
                "updated": chart.updated_at,
            }

    def _check_market_alert(self, chart) -> bool:
        s = self.settings.get_all()
        if not chart or not s.get("alert_enabled", True):
            return False
        threshold = float(s.get("alert_threshold_pct", 1.5))
        speed = float(getattr(chart, "speed_pct_per_hour", 0.0))
        pct = float(chart.change_pct)
        if not (abs(speed) >= threshold or abs(pct) >= threshold * 1.6):
            return False

        direction = "up" if (speed if abs(speed) >= threshold else pct) >= 0 else "down"
        key = (chart.ticker.upper(), direction)
        now = time.monotonic()
        if self._last_alert_key == key and (now - self._last_alert_at) < 1800:
            return False

        self._last_alert_key = key
        self._last_alert_at = now
        ui_lang = str(s.get("ui_lang", "ru"))
        title_key = "urgent_up_title" if direction == "up" else "urgent_down_title"
        title = tr(ui_lang, title_key).format(ticker=chart.title)
        price_str = f"{chart.last_price:,.1f}".replace(",", " ") if chart.last_price >= 1000 else f"{chart.last_price:.2f}"
        body = tr(ui_lang, "urgent_body").format(price=price_str, pct=pct, speed=speed)
        color = "green" if direction == "up" else "red"
        logger.warning("Срочный алерт: %s (%+.2f%%, скорость %+.2f%%/ч)", chart.title, pct, speed)
        self.enqueue_alert(title, body, color)
        return True

    def build_weather_scene(self) -> PreparedScene | None:
        s = self.settings.get_all()
        city = str(s.get("weather_city", config.DEFAULT_WEATHER_CITY)).strip() or config.DEFAULT_WEATHER_CITY
        ui_lang = str(s.get("ui_lang", "ru"))
        data = fetch_weather(city, ui_lang=ui_lang)
        if not data:
            logger.warning("Погода для «%s» не получена", city)
            return None
        gif_bytes = render_weather_gif(data, ui_lang=ui_lang)
        return build_prepared_scene(
            kind="weather",
            media_bytes=gif_bytes,
            mime="image/gif",
            label=f"{tr(ui_lang, 'lbl_weather')} • {data.city}",
            meta=f"{data.temp_c:+.0f}°C • {data.condition_text} • AQI {data.aqi or '—'}",
            loop=True,
        )

    def build_radar_scene(self) -> PreparedScene | None:
        s = self.settings.get_all()
        city = str(s.get("weather_city", config.DEFAULT_WEATHER_CITY)).strip() or config.DEFAULT_WEATHER_CITY
        ui_lang = str(s.get("ui_lang", "ru"))
        data = fetch_weather(city, ui_lang=ui_lang)
        if not data:
            logger.warning("Радар для «%s» не получен", city)
            return None
        gif_bytes = render_radar_gif(data, ui_lang=ui_lang)
        max_p = max(data.next_hours_prob) if data.next_hours_prob else 0
        return build_prepared_scene(
            kind="radar",
            media_bytes=gif_bytes,
            mime="image/gif",
            label=f"{tr(ui_lang, 'lbl_radar')} • {data.city}",
            meta=f"{max_p}% • {data.precipitation_mm:.1f} мм",
            loop=True,
        )

    def build_chart_scene(self, check_alert: bool = True) -> PreparedScene | None:
        s = self.settings.get_all()
        chart = fetch_moex_chart(
            s["ticker"],
            s["ticker_title"],
            s["ticker_type"],
            source=s.get("ticker_source"),
            exchange=s.get("ticker_exchange"),
        )
        if not chart:
            return None
        self._record_market(chart)
        if check_alert:
            self._check_market_alert(chart)
        ui_lang = str(s.get("ui_lang", "ru"))
        jpg_bytes = render_moex_jpg(chart, ui_lang=ui_lang)
        return build_prepared_scene(
            kind="chart",
            media_bytes=jpg_bytes,
            mime="image/jpeg",
            label=f"{tr(ui_lang, 'lbl_chart')} • {chart.title} ({chart.exchange})",
            meta=f"{chart.last_price:.2f} ({chart.change_pct:+.2f}%)",
            loop=False,
        )

    def build_board_scene(self) -> PreparedScene | None:
        preset = str(self.settings.get("board_preset", "moex"))
        board_title, items = fetch_market_board(preset=preset)
        if not items:
            logger.warning("Не удалось получить данные сводки 2×2 (%s)", preset)
            return None
        for it in items:
            self._record_market(it)
        jpg_bytes = render_board_jpg(items, board_title=board_title)
        return build_prepared_scene(
            kind="board",
            media_bytes=jpg_bytes,
            mime="image/jpeg",
            label=board_title,
            meta=" • ".join(f"{i.title} {i.change_pct:+.1f}%" for i in items[:3]),
            loop=False,
        )

    def build_pet_scene(self, fetch_quote: bool = False) -> PreparedScene:
        s = self.settings.get_all()
        if fetch_quote or self._market_info is None:
            active = fetch_moex_chart(
                s["ticker"],
                s["ticker_title"],
                s["ticker_type"],
                source=s.get("ticker_source"),
                exchange=s.get("ticker_exchange"),
            )
            if active:
                self._record_market(active)

        pct = self._market_info["pct"] if self._market_info else None
        price = self._market_info["last"] if self._market_info else None
        speed = self._market_info.get("speed") if self._market_info else None
        ticker_title = (self._market_info.get("title") if self._market_info else None) or str(s.get("ticker_title", "IMOEX"))
        character = str(s.get("pet_character", "auto"))
        anim_speed = str(s.get("pet_speed", "fast"))
        ui_lang = str(s.get("ui_lang", "ru"))
        snap = self.pet.snapshot(moex_change_pct=pct, name=str(s.get("pet_name", config.PET_NAME)))
        mood_label = tr_mood(snap.get("mood", "neutral"), ui_lang)
        gif_bytes = render_pet_gif(
            snap,
            moex_change_pct=pct,
            moex_price=price,
            speed_pct_per_hour=speed,
            character=character,
            anim_speed=anim_speed,
            ui_lang=ui_lang,
            ticker_title=ticker_title,
        )
        return build_prepared_scene(
            kind="pet",
            media_bytes=gif_bytes,
            mime="image/gif",
            label=f"{ticker_title} • LV {snap['level']}",
            meta=mood_label,
            loop=True,
        )

    def build_news_scene(self) -> PreparedScene | None:
        s = self.settings.get_all()
        lang = str(s.get("news_lang", config.DEFAULT_NEWS_LANG))
        ui_lang = str(s.get("ui_lang", "ru"))
        item = fetch_next_news(
            mark_seen=True,
            lang=lang,
            include_keywords=str(s.get("news_include", "")),
            exclude_keywords=str(s.get("news_exclude", "")),
            disabled_feeds=s.get("news_disabled_feeds") or [],
            custom_feeds=s.get("news_custom_feeds") or [],
        )
        if not item:
            logger.warning("Новости [%s] не получены", lang)
            return None
        logger.info("Новость [%s/%s]: %s", item.lang.upper(), item.source, item.title)
        gif_bytes = render_news_gif(item)
        # loop=False: плавно проявляется 1 раз и замирает на чётком финальном кадре для комфортного чтения!
        return build_prepared_scene(
            kind="news",
            media_bytes=gif_bytes,
            mime="image/gif",
            label=f"{tr(ui_lang, 'lbl_news')} • {item.source}",
            meta=item.title[:54],
            loop=False,
        )

    # -------------------- Status Payload for Web Control Panel --------------------

    def get_status(self) -> dict:
        s = self.settings.get_all()
        ui_lang = str(s.get("ui_lang", "ru"))
        pct = self._market_info["pct"] if self._market_info else None
        now = time.monotonic()

        timeline_rem = 0
        timeline_pct = 0
        if s["mode"] == "news_moex":
            rem = max(0, int(self._next_news_at - now))
            total = max(1, int(s.get("news_interval_min", 15)) * 60)
            timeline_rem = rem
            timeline_pct = max(0, min(100, int((1.0 - rem / total) * 100)))
            next_txt = tr(ui_lang, "next_news").format(m=rem // 60, s=rem % 60)
        elif s["mode"] == "carousel":
            rem = max(0, int(self._next_carousel_at - now))
            total = max(1.0, self._step_total_sec)
            timeline_rem = rem
            timeline_pct = max(0, min(100, int((1.0 - rem / total) * 100)))
            next_txt = tr(ui_lang, "next_carousel").format(m=rem // 60, s=rem % 60)
        else:
            next_txt = tr(ui_lang, "next_news_off")

        with self._state_lock:
            act = self._active_scene
            p_label = act.label if act else tr(ui_lang, "lbl_waiting")
            p_meta = act.meta if act else ""
            p_ver = self._preview_version
            active_kind = act.kind if act else "none"
            cached_kinds = list(self._scenes.keys())

        pet_snap = self.pet.snapshot(moex_change_pct=pct, name=str(s.get("pet_name", config.PET_NAME)))
        pet_snap["mood_label"] = tr_mood(pet_snap.get("mood", "neutral"), ui_lang)

        builtin_feeds = [
            {"id": f"{lg}:{name}", "name": name, "lang": lg, "url": url}
            for lg, rows in config.NEWS_FEEDS_BY_LANG.items()
            for name, _kind, url in rows
        ]

        return {
            "device_url": self.client.base_url,
            "online": self._online,
            "transport": self.client.transport_mode,
            "frames_streamed": self._frames_streamed,
            "active_kind": active_kind,
            "cached_kinds": cached_kinds,
            "timeline_pct": timeline_pct,
            "timeline_rem_sec": timeline_rem,
            "space": self._space,
            "imoex": self._market_info,
            "market": self._market_info,
            "settings": s,
            "presets": config.TICKER_PRESETS,
            "builtin_news_feeds": builtin_feeds,
            "news_feed_suggestions": config.NEWS_FEED_SUGGESTIONS,
            "pet": pet_snap,
            "pet_logs": list(self._pet_logs),
            "preview_label": p_label,
            "preview_meta": p_meta,
            "preview_version": p_ver,
            "next_news_text": next_txt,
            "logs": list(LOG_RING)[:40],
        }

    # -------------------- Thread 2: Real-Time RAM Display Streamer --------------------

    def _sync_night_brightness(self) -> None:
        if self._pending_brt is not None:
            val = self._pending_brt
            self._pending_brt = None
            if self.client.set_brightness(val):
                self._last_pushed_brt = val
            return

        s = self.settings.get_all()
        if not s.get("night_mode"):
            return
        is_night = _in_night_hours(
            datetime.now().hour,
            int(s.get("night_start_hour", 0)),
            int(s.get("night_end_hour", 8)),
        )
        target = int(s["night_brightness"] if is_night else s["day_brightness"])
        if self._last_pushed_brt != target:
            if self.client.set_brightness(target):
                self._last_pushed_brt = target
                self.settings.update({"brightness": target})

    def _poll_device_telemetry(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self._status_checked_at) < 40.0:
            return
        self._status_checked_at = now
        sp = self.client.get_free_space()
        if sp is not None:
            self._online = True
            self._space = sp
            if not self._cleaned_old_gifs and self.client.firmware_type == "open":
                self._cleaned_old_gifs = True
                if self.client.cleanup_open_gifs() > 0:
                    self._space = self.client.get_free_space() or sp
        else:
            self._online = self.client.check_connection()

    def _stream_loop(self) -> None:
        """Поток реального времени: стримит кадры активной сцены в экран кубика без записи во флеш."""
        rendered_scene_id: int = -1
        frame_idx: int = 0
        fail_backoff: float = 1.5

        self._poll_device_telemetry(force=True)

        while not self._stop_event.is_set():
            self._stream_wakeup.clear()
            self._sync_night_brightness()
            self._poll_device_telemetry(force=False)

            mode = str(self.settings.get("mode", "news_moex"))
            with self._state_lock:
                scene = self._active_scene

            if mode == "pause" and time.monotonic() >= self._hold_override_until:
                self._stream_wakeup.wait(timeout=1.5)
                continue

            if scene is None:
                self._stream_wakeup.wait(timeout=0.4)
                continue

            # Новая сцена -> отправляем полный кадр 0 (или полный GIF на старом стоке)
            if scene.scene_id != rendered_scene_id:
                t0 = time.perf_counter()
                ok = self.client.push_full_rgb565(
                    scene.frame0_565,
                    fallback_media=scene.preview_bytes,
                    filename="live.gif" if scene.preview_mime == "image/gif" else "live.jpg",
                )
                if ok:
                    self._online = True
                    self._frames_streamed += 1
                    rendered_scene_id = scene.scene_id
                    frame_idx = 0
                    fail_backoff = 1.5
                    dt_ms = (time.perf_counter() - t0) * 1000
                    logger.info(
                        "Экран [%s] -> %s (%.0f мс, %s, 0 флеш)",
                        scene.kind,
                        scene.label,
                        dt_ms,
                        self.client.transport_mode,
                    )
                    wait_s = scene.durations[0] if len(scene.frames) > 1 else 2.0
                    self._stream_wakeup.wait(timeout=wait_s)
                else:
                    self._online = False
                    self._stream_wakeup.wait(timeout=fail_backoff)
                    fail_backoff = min(10.0, fail_backoff * 1.6)
                continue

            # Мультикадровая анимация на Open Firmware (стримим дельта-прямоугольники в RAM!)
            n_frames = len(scene.frames)
            if n_frames > 1 and self.client.firmware_type == "open":
                if not scene.loop and frame_idx >= n_frames - 1:
                    # Незацикленная анимация (например, плавное появление новости) дошла до финального кадра
                    self._stream_wakeup.wait(timeout=1.5)
                    continue

                deltas = scene.step_deltas[frame_idx]
                next_idx = (frame_idx + 1) % n_frames
                t0 = time.perf_counter()
                ok = self.client.push_delta_rects(deltas, pil_to_rgb565(scene.frames[next_idx]))
                if ok:
                    self._online = True
                    self._frames_streamed += 1
                    frame_idx = next_idx
                    elapsed = time.perf_counter() - t0
                    target_dur = scene.durations[frame_idx]
                    # На HTTP fallback без TCP Turbo не частим чаще 1 кадра в 0.8 с
                    if self.client.transport_mode != "tcp_turbo":
                        target_dur = max(target_dur, 0.85)
                    rem_wait = max(0.03, target_dur - elapsed)
                    self._stream_wakeup.wait(timeout=rem_wait)
                else:
                    self._online = False
                    rendered_scene_id = -1  # При восстановлении связи перерисуем полный кадр
                    self._stream_wakeup.wait(timeout=fail_backoff)
                    fail_backoff = min(10.0, fail_backoff * 1.6)
            else:
                # Статичный экран (график, сводка 2×2, алерт) — просто ждём события, 0% трафика и 0% CPU!
                self._stream_wakeup.wait(timeout=2.0)

    # -------------------- Thread 1: Background Data & Mode Scheduler --------------------

    def _drain_data_commands(self) -> bool:
        handled = False
        while not self._stop_event.is_set():
            try:
                cmd, args = self._cmd_queue.get_nowait()
            except queue.Empty:
                break
            handled = True
            hold = int(args.get("hold", 0))
            activate = bool(args.get("activate", False))

            if cmd == "cleanup_flash":
                n = self.client.cleanup_open_gifs()
                self._poll_device_telemetry(force=True)
                logger.info("Очистка флеша завершена (удалено файлов: %d)", n)
            elif cmd in ("show_weather", "refresh_weather"):
                sc = self.build_weather_scene()
                if sc:
                    if cmd == "show_weather" or activate:
                        self._activate_scene(sc, hold_sec=hold)
                    else:
                        self._store_scene(sc)
            elif cmd in ("show_radar", "refresh_radar"):
                sc = self.build_radar_scene()
                if sc:
                    if cmd == "show_radar" or activate:
                        self._activate_scene(sc, hold_sec=hold)
                    else:
                        self._store_scene(sc)
            elif cmd in ("show_chart", "refresh_chart"):
                sc = self.build_chart_scene(check_alert=(cmd == "refresh_chart"))
                if sc:
                    if cmd == "show_chart" or activate:
                        self._activate_scene(sc, hold_sec=hold)
                    else:
                        self._store_scene(sc)
            elif cmd in ("show_board", "refresh_board"):
                sc = self.build_board_scene()
                if sc:
                    if cmd == "show_board" or activate:
                        self._activate_scene(sc, hold_sec=hold)
                    else:
                        self._store_scene(sc)
            elif cmd in ("show_pet", "refresh_pet"):
                sc = self.build_pet_scene(fetch_quote=(cmd == "show_pet"))
                if cmd == "show_pet" or activate:
                    self._activate_scene(sc, hold_sec=hold)
                else:
                    self._store_scene(sc)
            elif cmd == "show_news":
                sc = self.build_news_scene()
                if sc:
                    self._activate_scene(sc, hold_sec=hold or int(self.settings.get("news_display_sec", 25)))
            elif cmd == "refresh_all":
                cur_kind = self._target_kind_for_mode(str(self.settings.get("mode", "news_moex")))
                for kind, builder in (
                    ("weather", self.build_weather_scene),
                    ("radar", self.build_radar_scene),
                    ("chart", lambda: self.build_chart_scene(check_alert=False)),
                    ("pet", lambda: self.build_pet_scene(fetch_quote=False)),
                    ("board", self.build_board_scene),
                ):
                    sc = builder()
                    if sc:
                        self._store_scene(sc, activate_if_kind=cur_kind)
        return handled

    def run_once(self) -> None:
        sc_w = self.build_weather_scene()
        if sc_w:
            self.client.push_full_rgb565(sc_w.frame0_565, sc_w.preview_bytes, "weather.gif")
        logger.info("Режим --once завершён.")

    def run_forever(self) -> None:
        logger.info(
            "SmallTV v2.0 старт: %s | прошивка=%s | режим=%s",
            self.client.base_url,
            self.client.firmware_type,
            self.settings.get("mode"),
        )
        if self._stream_thread is None or not self._stream_thread.is_alive():
            self._stream_thread = threading.Thread(target=self._stream_loop, name="DisplayStreamer", daemon=True)
            self._stream_thread.start()

        last_weather_at = 0.0
        last_radar_at = 0.0
        last_chart_at = 0.0
        last_board_at = 0.0
        last_pet_at = 0.0

        init_mode = str(self.settings.get("mode", "news_moex"))
        self._next_news_at = time.monotonic() + (15.0 if init_mode == "news_moex" else 60.0)
        self._next_carousel_at = time.monotonic()

        carousel_steps = ("weather", "radar", "chart", "board", "pet", "news")

        while not self._stop_event.is_set():
            self._data_wakeup.clear()
            self._drain_data_commands()
            if self._stop_event.is_set():
                break

            now = time.monotonic()
            mode = str(self.settings.get("mode", "news_moex"))
            refresh_every = max(60, int(self.settings.get("chart_refresh_sec", config.CHART_REFRESH_SEC)))

            if now >= self._hold_override_until and mode != "pause":
                if mode == "weather":
                    if "weather" not in self._scenes or (now - last_weather_at) >= max(refresh_every, 300):
                        sc = self.build_weather_scene()
                        if sc:
                            self._store_scene(sc, activate_if_kind="weather")
                        last_weather_at = time.monotonic()

                elif mode == "radar":
                    if "radar" not in self._scenes or (now - last_radar_at) >= max(refresh_every, 300):
                        sc = self.build_radar_scene()
                        if sc:
                            self._store_scene(sc, activate_if_kind="radar")
                        last_radar_at = time.monotonic()

                elif mode == "news_moex":
                    if "chart" not in self._scenes or (now - last_chart_at) >= refresh_every:
                        sc = self.build_chart_scene(check_alert=True)
                        if sc:
                            self._store_scene(sc, activate_if_kind="chart")
                        last_chart_at = time.monotonic()

                    if now >= self._next_news_at:
                        interval_sec = int(self.settings.get("news_interval_min", 15)) * 60
                        hold_sec = int(self.settings.get("news_display_sec", 25))
                        self._next_news_at = time.monotonic() + interval_sec
                        sc_news = self.build_news_scene()
                        if sc_news:
                            self._activate_scene(sc_news, hold_sec=hold_sec)
                            self._data_wakeup.wait(timeout=hold_sec)
                            if self._stop_event.is_set():
                                break
                            if self._drain_data_commands():
                                continue
                            if self.settings.get("mode") == "news_moex" and "chart" in self._scenes:
                                self._activate_scene(self._scenes["chart"])

                elif mode == "carousel":
                    if now >= self._next_carousel_at:
                        active_steps = self._active_carousel_steps()
                        step = active_steps[self._carousel_idx % len(active_steps)]
                        self._carousel_idx += 1
                        step_sec = int(self.settings.get("carousel_step_min", 4)) * 60
                        self._step_started_at = now

                        if step == "news":
                            hold_sec = int(self.settings.get("news_display_sec", 25))
                            sc = self.build_news_scene()
                            if sc:
                                self._activate_scene(sc)
                                self._step_total_sec = float(hold_sec)
                                self._next_carousel_at = time.monotonic() + hold_sec
                            else:
                                self._step_total_sec = 2.0
                                self._next_carousel_at = time.monotonic() + 2
                        elif step == "weather":
                            sc = self.build_weather_scene() if (now - last_weather_at > 240 or "weather" not in self._scenes) else self._scenes["weather"]
                            if sc:
                                last_weather_at = time.monotonic()
                                self._activate_scene(sc)
                            self._step_total_sec = float(step_sec)
                            self._next_carousel_at = time.monotonic() + step_sec
                        elif step == "radar":
                            sc = self.build_radar_scene() if (now - last_radar_at > 240 or "radar" not in self._scenes) else self._scenes["radar"]
                            if sc:
                                last_radar_at = time.monotonic()
                                self._activate_scene(sc)
                            self._step_total_sec = float(step_sec)
                            self._next_carousel_at = time.monotonic() + step_sec
                        elif step == "chart":
                            sc = self.build_chart_scene() if (now - last_chart_at > 120 or "chart" not in self._scenes) else self._scenes["chart"]
                            if sc:
                                last_chart_at = time.monotonic()
                                self._activate_scene(sc)
                            self._step_total_sec = float(step_sec)
                            self._next_carousel_at = time.monotonic() + step_sec
                        elif step == "board":
                            sc = self.build_board_scene() if (now - last_board_at > 120 or "board" not in self._scenes) else self._scenes["board"]
                            if sc:
                                last_board_at = time.monotonic()
                                self._activate_scene(sc)
                            self._step_total_sec = float(step_sec)
                            self._next_carousel_at = time.monotonic() + step_sec
                        elif step == "pet":
                            sc = self.build_pet_scene(fetch_quote=(now - last_pet_at > 120))
                            last_pet_at = time.monotonic()
                            self._activate_scene(sc)
                            self._step_total_sec = float(step_sec)
                            self._next_carousel_at = time.monotonic() + step_sec

                elif mode == "board":
                    if "board" not in self._scenes or (now - last_board_at) >= refresh_every:
                        sc = self.build_board_scene()
                        if sc:
                            self._store_scene(sc, activate_if_kind="board")
                        last_board_at = time.monotonic()

                elif mode == "pet":
                    if "pet" not in self._scenes or (now - last_pet_at) >= min(refresh_every, 120):
                        sc = self.build_pet_scene(fetch_quote=True)
                        self._store_scene(sc, activate_if_kind="pet")
                        last_pet_at = time.monotonic()

            self._data_wakeup.wait(timeout=2.0)


def run_preview(use_mock: bool = False) -> None:
    """Генерирует локальные превью всех режимов в папку output/."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    news_item = mock_news_item() if use_mock else (fetch_next_news(mark_seen=False) or mock_news_item())
    news_bytes = render_news_gif(news_item)
    (OUTPUT_DIR / "preview_news.gif").write_bytes(news_bytes)

    chart_data = mock_moex_chart() if use_mock else (fetch_moex_chart() or mock_moex_chart())
    chart_bytes = render_moex_jpg(chart_data)
    (OUTPUT_DIR / "preview_moex.jpg").write_bytes(chart_bytes)

    board_title, board_items = mock_market_board() if use_mock else fetch_market_board("global")
    if not board_items:
        board_title, board_items = mock_market_board()
    board_bytes = render_board_jpg(board_items, board_title=board_title)
    (OUTPUT_DIR / "preview_board.jpg").write_bytes(board_bytes)

    pet = MarketPet()
    snap = pet.snapshot(moex_change_pct=chart_data.change_pct if chart_data else 1.2)
    pet_bytes = render_pet_gif(snap, moex_change_pct=1.2, ticker_title="IMOEX")
    (OUTPUT_DIR / "preview_pet.gif").write_bytes(pet_bytes)

    w_data = mock_weather("ru") if use_mock else (fetch_weather(config.DEFAULT_WEATHER_CITY, "ru") or mock_weather("ru"))
    w_bytes = render_weather_gif(w_data, ui_lang="ru")
    (OUTPUT_DIR / "preview_weather.gif").write_bytes(w_bytes)
    logger.info("Все 5 превью успешно сохранены в %s", OUTPUT_DIR)


def main() -> int:
    parser = argparse.ArgumentParser(description="SmallTV-Ultra v2.0 Control Center (Zero-Flash RAM Streamer)")
    parser.add_argument("--check", action="store_true", help="Проверить доступность SmallTV-Ultra")
    parser.add_argument("--preview", action="store_true", help="Сохранить превью всех режимов в output/")
    parser.add_argument("--mock", action="store_true", help="Использовать тестовые данные (с --preview)")
    parser.add_argument("--once", action="store_true", help="Отправить 1 экран и выйти")
    parser.add_argument("--no-web", action="store_true", help="Не запускать веб-пульт")
    parser.add_argument("--open", action="store_true", help="Автоматически открыть веб-пульт в браузере")
    args = parser.parse_args()

    if args.preview:
        run_preview(use_mock=args.mock)
        return 0

    controller = AppController()
    if args.check:
        return 0 if controller.client.check_connection() else 1

    if args.once:
        controller.run_once()
        return 0

    if not args.no_web:
        start_web_server(controller, host=config.WEB_HOST, port=config.WEB_PORT)
        if args.open:
            threading.Timer(0.8, lambda: webbrowser.open(f"http://{config.WEB_HOST}:{config.WEB_PORT}")).start()

    try:
        controller.run_forever()
    except KeyboardInterrupt:
        controller.stop()
        logger.info("Остановлено пользователем.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
