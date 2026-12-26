"""Потокобезопасное хранилище пользовательских настроек (settings.json)."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import autostart
import config
from paths import app_dir

SETTINGS_FILE = app_dir() / "settings.json"

DEFAULTS: dict[str, Any] = {
    "device_url": config.DEVICE_URL,
    "firmware_type": config.DEFAULT_FIRMWARE_TYPE,  # open | stock
    "api_token": config.DEFAULT_API_TOKEN,
    "weather_city": config.DEFAULT_WEATHER_CITY,
    "mode": config.DEFAULT_MODE,                    # news_moex | carousel | weather | board | pet | pause
    "ticker": config.MOEX_TICKER,
    "ticker_title": config.MOEX_DISPLAY_TITLE,
    "ticker_type": config.MOEX_ASSET_TYPE,
    "ticker_source": config.MOEX_SOURCE,          # moex | yahoo | binance
    "ticker_exchange": config.MOEX_EXCHANGE,
    "board_preset": "moex",                       # moex | china | us | crypto | global
    "news_lang": config.DEFAULT_NEWS_LANG,        # ru | zh | en | all
    "ui_lang": "ru",                              # ru | en | zh
    "news_interval_min": max(1, config.NEWS_INTERVAL_SEC // 60),
    "news_display_sec": config.NEWS_DISPLAY_SEC,
    "carousel_step_min": 4,                       # минут на каждый экран в режиме карусели
    "carousel_order": ["weather", "radar", "chart", "board", "pet", "news"],
    "carousel_disabled": [],
    "chart_refresh_sec": config.CHART_REFRESH_SEC,
    "news_include": "",                           # ключевые слова через запятую (включить)
    "news_exclude": "",                           # ключевые слова через запятую (скрыть)
    "news_disabled_feeds": [],                    # отключённые встроенные ленты ("ru:Лента" и т.п.)
    "news_custom_feeds": [],                      # пользовательские RSS/Atom ленты [{name, url, lang, enabled}]
    "alert_enabled": True,                        # срочные биржевые алерты
    "alert_threshold_pct": 1.5,                   # порог резкого движения (% в час)
    "night_mode": config.NIGHT_MODE_ENABLED,
    "night_start_hour": config.NIGHT_START_HOUR,
    "night_end_hour": config.NIGHT_END_HOUR,
    "day_brightness": config.DAY_BRIGHTNESS,
    "night_brightness": config.NIGHT_BRIGHTNESS,
    "brightness": config.DAY_BRIGHTNESS,
    "pet_name": config.PET_NAME,
    "pet_character": "auto",                      # auto | bull | bear
    "pet_speed": "fast",                          # slow | normal | fast
    "autostart": False,
}

VALID_MODES = {"news_moex", "carousel", "weather", "radar", "board", "pet", "pause"}


class SettingsStore:
    def __init__(self, path: Path = SETTINGS_FILE) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._data: dict[str, Any] = dict(DEFAULTS)
        self.load()
        self._data["autostart"] = autostart.is_autostart_enabled()

    def load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in DEFAULTS:
                        if key in raw:
                            self._data[key] = raw[key]
            except (OSError, json.JSONDecodeError):
                pass

    def save(self) -> None:
        try:
            self.path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass

    def get_all(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return self._data.get(key, default)

    def update(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "device_url" in patch and isinstance(patch["device_url"], str):
                url = patch["device_url"].strip().rstrip("/")
                if url and not url.startswith(("http://", "https://")):
                    url = "http://" + url
                if url:
                    self._data["device_url"] = url

            if "firmware_type" in patch and patch["firmware_type"] in ("open", "stock"):
                self._data["firmware_type"] = patch["firmware_type"]

            if "api_token" in patch and isinstance(patch["api_token"], str):
                tok = patch["api_token"].strip()[:128]
                if tok:
                    self._data["api_token"] = tok

            if "weather_city" in patch and isinstance(patch["weather_city"], str):
                city = patch["weather_city"].strip()[:64]
                if city:
                    self._data["weather_city"] = city

            if "mode" in patch and patch["mode"] in VALID_MODES:
                self._data["mode"] = patch["mode"]

            if "ticker" in patch and isinstance(patch["ticker"], str):
                code = patch["ticker"].strip()
                preset = next(
                    (p for p in config.TICKER_PRESETS if p["ticker"].upper() == code.upper()),
                    None,
                )
                if preset:
                    self._data["ticker"] = preset["ticker"]
                    self._data["ticker_title"] = preset["title"]
                    self._data["ticker_type"] = preset["type"]
                    self._data["ticker_source"] = preset.get("source", "moex")
                    self._data["ticker_exchange"] = preset.get("exchange", "MOEX")
                elif code:
                    self._data["ticker"] = code.upper()
                    self._data["ticker_title"] = str(patch.get("ticker_title") or code.upper())[:12]
                    t_type = str(patch.get("ticker_type") or "share")
                    self._data["ticker_type"] = t_type if t_type in ("index", "share", "currency", "crypto") else "share"
                    src = str(patch.get("ticker_source") or "moex")
                    self._data["ticker_source"] = src if src in ("moex", "yahoo", "binance") else "moex"
                    self._data["ticker_exchange"] = str(patch.get("ticker_exchange") or src.upper())[:10]

            if "board_preset" in patch and patch["board_preset"] in config.BOARD_PRESETS:
                self._data["board_preset"] = patch["board_preset"]

            if "news_lang" in patch and patch["news_lang"] in ("ru", "zh", "en", "all"):
                self._data["news_lang"] = patch["news_lang"]

            if "ui_lang" in patch and patch["ui_lang"] in ("ru", "en", "zh"):
                self._data["ui_lang"] = patch["ui_lang"]

            for key, lo, hi in (
                ("news_interval_min", 1, 180),
                ("news_display_sec", 8, 120),
                ("carousel_step_min", 1, 60),
                ("chart_refresh_sec", 60, 3600),
                ("night_start_hour", 0, 23),
                ("night_end_hour", 0, 23),
                ("day_brightness", 5, 100),
                ("night_brightness", 5, 100),
                ("brightness", 5, 100),
            ):
                if key in patch:
                    try:
                        val = int(patch[key])
                        self._data[key] = max(lo, min(hi, val))
                    except (TypeError, ValueError):
                        pass

            if "alert_threshold_pct" in patch:
                try:
                    val_f = float(patch["alert_threshold_pct"])
                    self._data["alert_threshold_pct"] = round(max(0.2, min(20.0, val_f)), 2)
                except (TypeError, ValueError):
                    pass

            for bkey in ("night_mode", "alert_enabled"):
                if bkey in patch:
                    self._data[bkey] = bool(patch[bkey])

            if "autostart" in patch:
                want = bool(patch["autostart"])
                if autostart.set_autostart(want):
                    self._data["autostart"] = want

            for skey in ("news_include", "news_exclude"):
                if skey in patch and isinstance(patch[skey], str):
                    self._data[skey] = patch[skey].strip()[:240]

            if "pet_name" in patch and isinstance(patch["pet_name"], str):
                name = patch["pet_name"].strip().upper()[:12]
                if name:
                    self._data["pet_name"] = name

            if "pet_character" in patch and patch["pet_character"] in ("auto", "bull", "bear"):
                self._data["pet_character"] = patch["pet_character"]

            if "pet_speed" in patch and patch["pet_speed"] in ("slow", "normal", "fast"):
                self._data["pet_speed"] = patch["pet_speed"]

            valid_slides = ("weather", "radar", "chart", "board", "pet", "news")
            if "carousel_order" in patch and isinstance(patch["carousel_order"], list):
                cleaned = [x for x in patch["carousel_order"] if x in valid_slides]
                for x in valid_slides:
                    if x not in cleaned:
                        cleaned.append(x)
                self._data["carousel_order"] = cleaned

            if "carousel_disabled" in patch and isinstance(patch["carousel_disabled"], list):
                self._data["carousel_disabled"] = [x for x in patch["carousel_disabled"] if x in valid_slides]

            if "news_disabled_feeds" in patch and isinstance(patch["news_disabled_feeds"], list):
                self._data["news_disabled_feeds"] = [
                    str(x).strip()[:80] for x in patch["news_disabled_feeds"] if isinstance(x, str) and x.strip()
                ][:50]

            if "news_custom_feeds" in patch and isinstance(patch["news_custom_feeds"], list):
                clean_feeds = []
                for row in patch["news_custom_feeds"][:30]:
                    if not isinstance(row, dict):
                        continue
                    url = str(row.get("url", "")).strip()[:400]
                    if not url.startswith(("http://", "https://")):
                        continue
                    name = str(row.get("name", "")).strip()[:28] or "RSS"
                    lg = str(row.get("lang", "ru")).strip().lower()
                    if lg not in ("ru", "en", "zh"):
                        lg = "ru"
                    clean_feeds.append({
                        "name": name,
                        "url": url,
                        "lang": lg,
                        "enabled": bool(row.get("enabled", True)),
                    })
                self._data["news_custom_feeds"] = clean_feeds

            self.save()
            return dict(self._data)
