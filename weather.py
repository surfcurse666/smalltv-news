"""Живая погода и прогноз осадков (радар) через бесплатный Open-Meteo API (без ключей)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
import requests

import config

logger = logging.getLogger(__name__)

_GEO_CACHE: dict[str, tuple[float, float, str]] = {}


@dataclass
class WeatherData:
    city: str
    temp_c: float
    feels_like_c: float
    humidity: int
    wind_ms: float
    precipitation_mm: float
    weather_code: int
    category: str              # clear | partly_cloudy | cloudy | fog | rain | snow | storm
    condition_text: str
    is_day: bool
    aqi: int | None
    uv_index: float | None
    next_hours_labels: list[str]
    next_hours_prob: list[int]
    next_hours_mm: list[float]
    updated_at: str
    next_hours_temp: list[float] | None = None
    next_hours_cats: list[str] | None = None
    lat: float = 55.0084
    lon: float = 82.9357
    sunrise: str = "08:30"
    sunset: str = "16:30"
    daylight_pct: int = 50
    daylight_label: str = "08:00"


WMO_CONDITIONS: dict[str, dict[str, str]] = {
    "clear": {"ru": "Ясно", "en": "Clear Sky", "zh": "晴朗"},
    "partly_cloudy": {"ru": "Переменная облачность", "en": "Partly Cloudy", "zh": "多云"},
    "cloudy": {"ru": "Пасмурно", "en": "Overcast", "zh": "阴天"},
    "fog": {"ru": "Туман", "en": "Foggy", "zh": "有雾"},
    "rain": {"ru": "Дождь", "en": "Rain", "zh": "降雨"},
    "snow": {"ru": "Снег", "en": "Snowfall", "zh": "降雪"},
    "storm": {"ru": "Гроза", "en": "Thunderstorm", "zh": "雷阵雨"},
}


def _wmo_to_category(code: int) -> str:
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly_cloudy"
    if code == 3:
        return "cloudy"
    if code in (45, 48):
        return "fog"
    if code in (71, 73, 75, 77, 85, 86):
        return "snow"
    if code in (95, 96, 99):
        return "storm"
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rain"
    return "partly_cloudy"


def _make_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = config.USE_SYSTEM_PROXY
    s.headers.update({"User-Agent": "SmallTV-News/2.0"})
    return s


def _geocode_city(city: str, ui_lang: str = "ru") -> tuple[float, float, str] | None:
    key = f"{city.strip().lower()}:{ui_lang}"
    if key in _GEO_CACHE:
        return _GEO_CACHE[key]
    try:
        resp = _make_session().get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": city.strip(), "count": 1, "language": ui_lang, "format": "json"},
            timeout=config.HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        results = resp.json().get("results") or []
        if not results:
            return None
        top = results[0]
        res = (float(top["latitude"]), float(top["longitude"]), str(top.get("name") or city))
        _GEO_CACHE[key] = res
        return res
    except Exception as exc:
        logger.warning("Ошибка геокодинга города '%s': %s", city, exc)
        return None


def fetch_weather(city: str = "Новосибирск", ui_lang: str = "ru") -> WeatherData | None:
    """Загружает текущую погоду, осадки по часам (радар) и AQI/UV."""
    geo = _geocode_city(city or "Новосибирск", ui_lang=ui_lang)
    if not geo:
        # Запасные координаты (Новосибирск)
        geo = (55.0084, 82.9357, city or "Новосибирск")
    lat, lon, display_city = geo

    session = _make_session()
    try:
        resp = session.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,relative_humidity_2m,apparent_temperature,is_day,precipitation,weather_code,wind_speed_10m",
                "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code",
                "daily": "sunrise,sunset",
                "forecast_days": 2,
                "timezone": "auto",
                "wind_speed_unit": "ms",
            },
            timeout=config.HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        logger.error("Ошибка загрузки погоды (%s): %s", display_city, exc)
        return None

    cur = data.get("current") or {}
    code = int(cur.get("weather_code", 0))
    cat = _wmo_to_category(code)
    lg = ui_lang if ui_lang in ("ru", "en", "zh") else "ru"
    cond_text = WMO_CONDITIONS.get(cat, WMO_CONDITIONS["partly_cloudy"]).get(lg, cat)

    # Почасовой радар осадков на ближайшие 6 часов
    hourly = data.get("hourly") or {}
    h_times = hourly.get("time") or []
    h_temps = hourly.get("temperature_2m") or []
    h_probs = hourly.get("precipitation_probability") or []
    h_mms = hourly.get("precipitation") or []
    h_codes = hourly.get("weather_code") or []
    cur_time = str(cur.get("time", ""))[:13]

    start_idx = 0
    for i, ts in enumerate(h_times):
        if str(ts)[:13] >= cur_time:
            start_idx = i
            break

    labels: list[str] = []
    temps: list[float] = []
    probs: list[int] = []
    mms: list[float] = []
    cats: list[str] = []
    for i in range(start_idx, min(start_idx + 6, len(h_times))):
        labels.append(str(h_times[i])[11:13])
        temps.append(float(h_temps[i]) if i < len(h_temps) and h_temps[i] is not None else float(cur.get("temperature_2m", 0.0)))
        probs.append(int(h_probs[i] or 0) if i < len(h_probs) else 0)
        mms.append(float(h_mms[i] or 0.0) if i < len(h_mms) else 0.0)
        cats.append(_wmo_to_category(int(h_codes[i])) if i < len(h_codes) and h_codes[i] is not None else cat)

    # Качество воздуха (AQI) и UV — опционально
    aqi: int | None = None
    uv: float | None = None
    try:
        aq = session.get(
            "https://air-quality-api.open-meteo.com/v1/air-quality",
            params={"latitude": lat, "longitude": lon, "current": "european_aqi,uv_index"},
            timeout=4,
        )
        if aq.ok:
            aq_cur = aq.json().get("current") or {}
            if aq_cur.get("european_aqi") is not None:
                aqi = int(aq_cur["european_aqi"])
            if aq_cur.get("uv_index") is not None:
                uv = float(aq_cur["uv_index"])
    except Exception:
        pass

    # Расчёт прогресса и длительности светового дня по реальным sunrise/sunset
    daily = data.get("daily") or {}
    sr_list = daily.get("sunrise") or []
    ss_list = daily.get("sunset") or []
    sunrise_str = str(sr_list[0])[11:16] if sr_list else "07:30"
    sunset_str = str(ss_list[0])[11:16] if ss_list else "18:30"
    daylight_pct = 50
    daylight_label = "10:00"
    try:
        sr_h, sr_m = map(int, sunrise_str.split(":"))
        ss_h, ss_m = map(int, sunset_str.split(":"))
        sr_min = sr_h * 60 + sr_m
        ss_min = ss_h * 60 + ss_m
        dur_min = max(60, ss_min - sr_min)
        daylight_label = f"{dur_min // 60:02d}:{dur_min % 60:02d}"
        cur_hm = str(cur.get("time", ""))[11:16]
        if len(cur_hm) == 5:
            ch, cm = map(int, cur_hm.split(":"))
            now_min = ch * 60 + cm
        else:
            now_dt = datetime.now()
            now_min = now_dt.hour * 60 + now_dt.minute
        if sr_min <= now_min <= ss_min:
            daylight_pct = int(round((now_min - sr_min) * 100.0 / dur_min))
        else:
            night_dur = max(60, 1440 - dur_min)
            elapsed_night = (now_min - ss_min) if now_min > ss_min else (1440 - ss_min + now_min)
            daylight_pct = int(round(elapsed_night * 100.0 / night_dur))
        daylight_pct = max(4, min(96, daylight_pct))
    except Exception:
        pass

    return WeatherData(
        city=display_city,
        temp_c=float(cur.get("temperature_2m", 0.0)),
        feels_like_c=float(cur.get("apparent_temperature", cur.get("temperature_2m", 0.0))),
        humidity=int(cur.get("relative_humidity_2m", 0)),
        wind_ms=float(cur.get("wind_speed_10m", 0.0)),
        precipitation_mm=float(cur.get("precipitation", 0.0)),
        weather_code=code,
        category=cat,
        condition_text=cond_text,
        is_day=bool(cur.get("is_day", 1)),
        aqi=aqi,
        uv_index=uv,
        next_hours_labels=labels or ["+1", "+2", "+3", "+4", "+5", "+6"],
        next_hours_prob=probs or [0, 0, 0, 0, 0, 0],
        next_hours_mm=mms or [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
        updated_at=datetime.now().strftime("%H:%M"),
        next_hours_temp=temps or [float(cur.get("temperature_2m", 0.0))] * 6,
        next_hours_cats=cats or [cat] * 6,
        lat=lat,
        lon=lon,
        sunrise=sunrise_str,
        sunset=sunset_str,
        daylight_pct=daylight_pct,
        daylight_label=daylight_label,
    )


def mock_weather(ui_lang: str = "ru") -> WeatherData:
    lg = ui_lang if ui_lang in ("ru", "en", "zh") else "ru"
    return WeatherData(
        city="Новосибирск" if lg == "ru" else ("Novosibirsk" if lg == "en" else "新西伯利亚"),
        temp_c=-6.4,
        feels_like_c=-11.2,
        humidity=78,
        wind_ms=4.8,
        precipitation_mm=0.9,
        weather_code=73,
        category="snow",
        condition_text=WMO_CONDITIONS["snow"][lg],
        is_day=False,
        aqi=28,
        uv_index=0.0,
        next_hours_labels=["06", "07", "08", "09", "10", "11"],
        next_hours_prob=[75, 85, 60, 40, 25, 15],
        next_hours_mm=[0.8, 1.2, 0.5, 0.2, 0.0, 0.0],
        updated_at=datetime.now().strftime("%H:%M"),
        next_hours_temp=[-14.0, -15.0, -15.0, -14.0, -13.0, -12.0],
        next_hours_cats=["snow", "snow", "cloudy", "cloudy", "partly_cloudy", "clear"],
    )
