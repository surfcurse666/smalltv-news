"""Главный модуль: планировщик (Новости + MOEX, Сводка 2×2, Биржевой тамагочи) + веб-пульт."""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime
import logging
from pathlib import Path
import queue
import sys
import threading
import time
import webbrowser

import config
from i18n import tr, tr_mood
from moex import fetch_market_board, fetch_moex_chart, mock_market_board, mock_moex_chart
from news import fetch_next_news, mock_news_item
from pet import MarketPet
from renderer import (
    render_alert_jpg,
    render_board_jpg,
    render_moex_jpg,
    render_news_gif,
    render_pet_gif,
)
from settings_store import SettingsStore
from smalltv import SmallTVClient
from web_ui import start_web_server

OUTPUT_DIR = Path(__file__).parent / "output"

LOG_RING: deque[str] = deque(maxlen=40)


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
    def __init__(self, client: SmallTVClient) -> None:
        self.client = client
        self.settings = SettingsStore()
        self.pet = MarketPet(default_name=str(self.settings.get("pet_name", config.PET_NAME)))
        self._queue: queue.Queue[tuple[str, dict]] = queue.Queue()
        self._wakeup = threading.Event()
        self._preview_lock = threading.Lock()

        self._preview_bytes: bytes = b""
        self._preview_mime: str = "image/jpeg"
        self._preview_label: str = "Ожидание…"
        self._preview_meta: str = ""
        self._preview_version: int = 0

        self._online: bool = False
        self._space: dict | None = None
        self._imoex_info: dict | None = None
        self._last_chart_sig: tuple | None = None
        self._last_board_sig: tuple | None = None
        self._last_pet_sig: tuple | None = None
        self._last_pushed_brt: int | None = None
        self._next_news_at: float = time.monotonic()
        self._status_checked_at: float = 0.0
        self._hold_override_until: float = 0.0

    def _set_preview(self, data: bytes, mime: str, label: str, meta: str) -> None:
        with self._preview_lock:
            self._preview_bytes = data
            self._preview_mime = mime
            self._preview_label = label
            self._preview_meta = meta
            self._preview_version += 1

    def get_preview(self) -> tuple[bytes, str]:
        with self._preview_lock:
            if self._preview_bytes:
                return self._preview_bytes, self._preview_mime
        # Стартовая заглушка, пока первый кадр не готов
        data = render_alert_jpg("SmallTV-Ultra", "Загрузка данных…", "blue")
        return data, "image/jpeg"

    def update_settings(self, patch: dict) -> dict:
        prev_ticker = self.settings.get("ticker")
        prev_mode = self.settings.get("mode")
        updated = self.settings.update(patch)
        if updated.get("ticker") != prev_ticker:
            self._last_chart_sig = None
            self._last_pet_sig = None
            self._imoex_info = None
        if patch.get("board_preset"):
            self._last_board_sig = None
        if patch.get("ui_lang"):
            self._last_chart_sig = None
            self._last_pet_sig = None
            cur_mode = updated.get("mode")
            if cur_mode == "pet":
                self._queue.put(("show_pet", {"force": True}))
            elif cur_mode == "news_moex":
                self._queue.put(("show_chart", {}))
        if patch.get("pet_character") or patch.get("pet_speed"):
            self._last_pet_sig = None
        if updated.get("mode") != prev_mode:
            self._hold_override_until = 0.0
            if updated["mode"] == "news_moex":
                self._next_news_at = time.monotonic()
        self._wakeup.set()
        return updated

    def enqueue_action(self, action: str) -> str:
        s = self.settings.get_all()
        ui_lang = str(s.get("ui_lang", "ru"))
        ticker_title = str(s.get("ticker_title", s.get("ticker", "IMOEX")))
        key_map = {
            "show_news": "act_news",
            "show_chart": "act_chart",
            "show_board": "act_board",
            "show_pet": "act_pet",
        }
        if action not in key_map:
            return tr(ui_lang, "act_unknown")
        self._queue.put((action, {}))
        self._wakeup.set()
        return tr(ui_lang, key_map[action]).format(ticker=ticker_title)

    def enqueue_alert(self, title: str, body: str, color: str) -> str:
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        self._queue.put(("show_alert", {"title": title, "body": body, "color": color}))
        self._wakeup.set()
        return tr(ui_lang, "act_alert")

    def pet_interact(self, action: str) -> dict:
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        snap = self.pet.apply_action(action)
        snap["mood_label"] = tr_mood(snap.get("mood", "neutral"), ui_lang)
        self._last_pet_sig = None
        if self.settings.get("mode") == "pet":
            self._queue.put(("show_pet", {"force": True}))
            self._wakeup.set()
        return snap

    def apply_brightness(self, value: int, night_mode: bool | None = None) -> bool:
        patch: dict = {"brightness": value, "day_brightness": value}
        if night_mode is not None:
            patch["night_mode"] = bool(night_mode)
        self.settings.update(patch)
        ok = self.client.set_brightness(value)
        if ok:
            self._last_pushed_brt = value
        return ok

    def _refresh_device_health(self, force: bool = False) -> None:
        now = time.monotonic()
        if not force and now - self._status_checked_at < 120:
            return
        self._status_checked_at = now
        space = self.client.get_free_space()
        if space is not None:
            self._online = True
            self._space = space
        else:
            self._online = self.client.check_connection()

    def _sync_night_brightness(self) -> None:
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

    def _record_market(self, chart) -> None:
        if not chart:
            return
        active_ticker = str(self.settings.get("ticker", config.MOEX_TICKER)).upper()
        if chart.ticker.upper() == active_ticker or self._imoex_info is None:
            self._imoex_info = {
                "ticker": chart.ticker,
                "title": chart.title,
                "exchange": getattr(chart, "exchange", "MOEX"),
                "last": round(chart.last_price, 2),
                "pct": round(chart.change_pct, 2),
                "speed": round(getattr(chart, "speed_pct_per_hour", 0.0), 2),
                "updated": chart.updated_at,
            }

    def show_news(self) -> bool:
        s = self.settings.get_all()
        lang = str(s.get("news_lang", config.DEFAULT_NEWS_LANG))
        ui_lang = str(s.get("ui_lang", "ru"))
        item = fetch_next_news(mark_seen=True, lang=lang)
        if not item:
            logger.warning("Новости [%s] не получены", lang)
            return False
        logger.info("Новость [%s/%s/%s]: %s", item.lang.upper(), item.source, item.sentiment, item.title)
        gif_bytes = render_news_gif(item)
        self._set_preview(
            gif_bytes,
            "image/gif",
            f"{tr(ui_lang, 'lbl_news')} • {item.source}",
            f"{len(gif_bytes) / 1024:.1f} KB • {item.title[:48]}",
        )
        ok = self.client.push_bytes(gif_bytes, config.DEVICE_NEWS_FILENAME, "image/gif")
        self._online = ok
        return ok

    def show_chart(self, force_upload: bool = False) -> bool:
        s = self.settings.get_all()
        chart = fetch_moex_chart(
            s["ticker"],
            s["ticker_title"],
            s["ticker_type"],
            source=s.get("ticker_source"),
            exchange=s.get("ticker_exchange"),
        )
        if not chart:
            return False
        self._record_market(chart)
        ui_lang = str(s.get("ui_lang", "ru"))
        sig = (
            chart.ticker,
            chart.timeframe_label,
            round(chart.last_price, 3),
            len(chart.points),
            chart.timestamps[-1] if chart.timestamps else "",
            ui_lang,
        )
        jpg_bytes = render_moex_jpg(chart, ui_lang=ui_lang)
        self._set_preview(
            jpg_bytes,
            "image/jpeg",
            f"{tr(ui_lang, 'lbl_chart')} • {chart.title} ({chart.exchange})",
            f"{chart.last_price:.2f} ({chart.change_pct:+.2f}%) • {len(jpg_bytes) / 1024:.1f} KB",
        )
        if force_upload or sig != self._last_chart_sig:
            ok = self.client.push_bytes(jpg_bytes, config.DEVICE_CHART_FILENAME, "image/jpeg")
            if ok:
                self._last_chart_sig = sig
            self._online = ok
            return ok
        logger.info("Цена %s не изменилась (%.2f) — запись во флеш пропущена", chart.title, chart.last_price)
        return self.client.show_image(config.DEVICE_CHART_FILENAME)

    def show_board(self, force_upload: bool = False) -> bool:
        preset = str(self.settings.get("board_preset", "moex"))
        board_title, items = fetch_market_board(preset=preset)
        if not items:
            logger.warning("Не удалось получить данные сводки 2×2 (%s)", preset)
            return False
        for it in items:
            self._record_market(it)
        sig = (preset,) + tuple((i.ticker, round(i.last_price, 3), round(i.change_pct, 2)) for i in items)
        jpg_bytes = render_board_jpg(items, board_title=board_title)
        self._set_preview(
            jpg_bytes,
            "image/jpeg",
            board_title,
            f"{len(items)} • {len(jpg_bytes) / 1024:.1f} KB",
        )
        if force_upload or sig != self._last_board_sig:
            ok = self.client.push_bytes(jpg_bytes, config.DEVICE_BOARD_FILENAME, "image/jpeg")
            if ok:
                self._last_board_sig = sig
            self._online = ok
            return ok
        return self.client.show_image(config.DEVICE_BOARD_FILENAME)

    def show_pet(self, force_upload: bool = False) -> bool:
        # Тамагочи реагирует на ВЫБРАННЫЙ в настройках индекс/тикер
        s = self.settings.get_all()
        active = fetch_moex_chart(
            s["ticker"],
            s["ticker_title"],
            s["ticker_type"],
            source=s.get("ticker_source"),
            exchange=s.get("ticker_exchange"),
        )
        if active:
            self._record_market(active)
        pct = self._imoex_info["pct"] if self._imoex_info else None
        price = self._imoex_info["last"] if self._imoex_info else None
        speed = self._imoex_info.get("speed") if self._imoex_info else None
        ticker_title = (self._imoex_info.get("title") if self._imoex_info else None) or str(s.get("ticker_title", "IMOEX"))
        character = str(s.get("pet_character", "auto"))
        anim_speed = str(s.get("pet_speed", "fast"))
        ui_lang = str(s.get("ui_lang", "ru"))
        snap = self.pet.snapshot(moex_change_pct=pct, name=str(s.get("pet_name", config.PET_NAME)))
        mood_label = tr_mood(snap.get("mood", "neutral"), ui_lang)
        sig = (
            ticker_title,
            snap["mood"],
            snap["level"],
            snap["hunger"] // 10,
            snap["happy"] // 10,
            snap["energy"] // 10,
            round(pct, 2) if pct is not None else None,
            round(speed, 2) if speed is not None else None,
            character,
            anim_speed,
            ui_lang,
        )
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
        self._set_preview(
            gif_bytes,
            "image/gif",
            f"{ticker_title} • LV {snap['level']}",
            f"{mood_label} • {len(gif_bytes) / 1024:.1f} KB",
        )
        if force_upload or sig != self._last_pet_sig:
            ok = self.client.push_bytes(gif_bytes, config.DEVICE_PET_FILENAME, "image/gif")
            if ok:
                self._last_pet_sig = sig
            self._online = ok
            return ok
        return self.client.show_image(config.DEVICE_PET_FILENAME)

    def show_alert(self, title: str, body: str, color: str = "blue") -> bool:
        ui_lang = str(self.settings.get("ui_lang", "ru"))
        jpg_bytes = render_alert_jpg(title, body, color, ui_lang=ui_lang)
        self._set_preview(jpg_bytes, "image/jpeg", tr(ui_lang, "lbl_alert"), title[:40] or tr(ui_lang, "lbl_alert"))
        ok = self.client.push_bytes(jpg_bytes, config.DEVICE_ALERT_FILENAME, "image/jpeg")
        self._online = ok
        if ok:
            self._hold_override_until = time.monotonic() + 30
        return ok

    def get_status(self) -> dict:
        s = self.settings.get_all()
        ui_lang = str(s.get("ui_lang", "ru"))
        pct = self._imoex_info["pct"] if self._imoex_info else None
        rem = max(0, int(self._next_news_at - time.monotonic()))
        next_txt = (
            tr(ui_lang, "next_news").format(m=rem // 60, s=rem % 60)
            if s["mode"] == "news_moex"
            else tr(ui_lang, "next_news_off")
        )
        pet_snap = self.pet.snapshot(moex_change_pct=pct, name=str(s.get("pet_name", config.PET_NAME)))
        pet_snap["mood_label"] = tr_mood(pet_snap.get("mood", "neutral"), ui_lang)
        return {
            "device_url": self.client.base_url,
            "online": self._online,
            "space": self._space,
            "imoex": self._imoex_info,
            "market": self._imoex_info,
            "settings": s,
            "presets": config.TICKER_PRESETS,
            "pet": pet_snap,
            "preview_label": self._preview_label,
            "preview_meta": self._preview_meta,
            "preview_version": self._preview_version,
            "next_news_text": next_txt,
            "logs": list(LOG_RING)[:25],
        }

    def _drain_commands(self) -> bool:
        handled = False
        while True:
            try:
                cmd, args = self._queue.get_nowait()
            except queue.Empty:
                break
            handled = True
            if cmd == "show_news":
                self.show_news()
                self._hold_override_until = time.monotonic() + int(self.settings.get("news_display_sec", 25))
            elif cmd == "show_chart":
                self.show_chart(force_upload=True)
                self._hold_override_until = time.monotonic() + 60
            elif cmd == "show_board":
                self.show_board(force_upload=True)
                self._hold_override_until = time.monotonic() + 60
            elif cmd == "show_pet":
                self.show_pet(force_upload=bool(args.get("force", True)))
                self._hold_override_until = time.monotonic() + 60
            elif cmd == "show_alert":
                self.show_alert(args.get("title", ""), args.get("body", ""), args.get("color", "blue"))
        return handled

    def run_once(self) -> None:
        self.show_news()
        hold = int(self.settings.get("news_display_sec", config.NEWS_DISPLAY_SEC))
        logger.info("Держу новость %d с…", hold)
        time.sleep(hold)
        self.show_chart(force_upload=True)
        logger.info("Режим --once завершён.")

    def run_forever(self) -> None:
        logger.info(
            "Старт: устройство=%s | режим=%s | тикер=%s",
            self.client.base_url,
            self.settings.get("mode"),
            self.settings.get("ticker"),
        )
        self._refresh_device_health(force=True)
        last_refresh = 0.0
        self._next_news_at = time.monotonic()

        while True:
            self._wakeup.clear()
            self._drain_commands()
            self._sync_night_brightness()
            self._refresh_device_health()

            now = time.monotonic()
            mode = self.settings.get("mode", "news_moex")
            refresh_every = int(self.settings.get("chart_refresh_sec", config.CHART_REFRESH_SEC))

            if now >= self._hold_override_until:
                if mode == "news_moex":
                    if now >= self._next_news_at:
                        interval_sec = int(self.settings.get("news_interval_min", 15)) * 60
                        hold_sec = int(self.settings.get("news_display_sec", 25))
                        self._next_news_at = now + interval_sec
                        ok = self.show_news()
                        if ok:
                            logger.info("Держу новость %d с…", hold_sec)
                            self._wakeup.wait(timeout=hold_sec)
                            if self._drain_commands():
                                continue
                            if self.settings.get("mode") != "news_moex":
                                continue
                        self.show_chart(force_upload=False)
                        last_refresh = time.monotonic()
                    elif now - last_refresh >= refresh_every:
                        self.show_chart(force_upload=False)
                        last_refresh = time.monotonic()

                elif mode == "board":
                    if now - last_refresh >= refresh_every:
                        self.show_board(force_upload=False)
                        last_refresh = time.monotonic()

                elif mode == "pet":
                    if now - last_refresh >= min(refresh_every, 120):
                        self.show_pet(force_upload=False)
                        last_refresh = time.monotonic()

            self._wakeup.wait(timeout=3.0)


def run_preview(use_mock: bool = False) -> None:
    """Генерирует локальные превью всех режимов в папку output/."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    news_item = mock_news_item() if use_mock else (fetch_next_news(mark_seen=False) or mock_news_item())
    if use_mock:
        news_item.sentiment = "neutral"
    news_bytes = render_news_gif(news_item)
    (OUTPUT_DIR / "preview_news.gif").write_bytes(news_bytes)
    logger.info("Сохранён preview_news.gif (%.1f КБ) — [%s] %s", len(news_bytes) / 1024, news_item.sentiment, news_item.title)

    chart_data = mock_moex_chart() if use_mock else (fetch_moex_chart() or mock_moex_chart())
    chart_bytes = render_moex_jpg(chart_data)
    (OUTPUT_DIR / "preview_moex.jpg").write_bytes(chart_bytes)
    logger.info("Сохранён preview_moex.jpg (%.1f КБ) — %s: %.2f", len(chart_bytes) / 1024, chart_data.title, chart_data.last_price)

    board_title, board_items = mock_market_board() if use_mock else fetch_market_board("global")
    if not board_items:
        board_title, board_items = mock_market_board()
    board_bytes = render_board_jpg(board_items, board_title=board_title)
    (OUTPUT_DIR / "preview_board.jpg").write_bytes(board_bytes)
    logger.info("Сохранён preview_board.jpg (%.1f КБ) — %s (%d тикера)", len(board_bytes) / 1024, board_title, len(board_items))

    pet = MarketPet()
    pct = chart_data.change_pct if chart_data else 1.2
    spd = getattr(chart_data, "speed_pct_per_hour", 0.45) if chart_data else 0.45
    snap = pet.snapshot(moex_change_pct=pct)
    pet_bytes = render_pet_gif(
        snap,
        moex_change_pct=pct,
        moex_price=chart_data.last_price if chart_data else None,
        speed_pct_per_hour=spd,
    )
    (OUTPUT_DIR / "preview_pet.gif").write_bytes(pet_bytes)
    logger.info("Сохранён preview_pet.gif (%.1f КБ) — настроение: %s", len(pet_bytes) / 1024, snap["mood_label"])


def main() -> int:
    parser = argparse.ArgumentParser(description="SmallTV-Ultra: Новости, MOEX, Сводка 2×2, Тамагочи + веб-пульт")
    parser.add_argument("--check", action="store_true", help="Проверить доступность SmallTV-Ultra")
    parser.add_argument("--preview", action="store_true", help="Сохранить превью всех режимов в output/")
    parser.add_argument("--mock", action="store_true", help="Использовать тестовые данные (с --preview)")
    parser.add_argument("--once", action="store_true", help="Выполнить 1 цикл (новость -> график) и выйти")
    parser.add_argument("--no-web", action="store_true", help="Не запускать веб-пульт")
    parser.add_argument("--open", action="store_true", help="Автоматически открыть веб-пульт в браузере")
    args = parser.parse_args()

    if args.preview:
        run_preview(use_mock=args.mock)
        return 0

    client = SmallTVClient(config.DEVICE_URL)
    if args.check:
        return 0 if client.check_connection() else 1

    controller = AppController(client)
    if args.once:
        controller.run_once()
        return 0

    if not args.no_web:
        start_web_server(controller, host=config.WEB_HOST, port=config.WEB_PORT)
        if args.open:
            threading.Timer(1.0, lambda: webbrowser.open(f"http://{config.WEB_HOST}:{config.WEB_PORT}")).start()

    try:
        controller.run_forever()
    except KeyboardInterrupt:
        logger.info("Остановлено пользователем.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
