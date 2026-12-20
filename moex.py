"""Получение котировок и свечей: MOEX (Россия), Yahoo Finance (Китай/Гонконг/США/Сырьё), Binance (Крипто)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import math
from urllib.parse import quote
import requests

import config

logger = logging.getLogger(__name__)

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/125.0",
}


def _make_session() -> requests.Session:
    s = requests.Session()
    s.trust_env = config.USE_SYSTEM_PROXY
    s.headers.update(HTTP_HEADERS)
    return s


@dataclass
class MoexChartData:
    ticker: str
    title: str
    timeframe_label: str
    last_price: float
    open_price: float
    change_abs: float
    change_pct: float
    high_price: float
    low_price: float
    points: list[float]
    timestamps: list[str]
    updated_at: str
    speed_pct_per_hour: float = 0.0
    exchange: str = "MOEX"


def _calc_speed_pct_per_hour(points: list[float], timestamps: list[str]) -> float:
    """Считает скорость изменения цены (в % в час) по последним свечам."""
    if len(points) < 2:
        return 0.0
    lookback = min(6, len(points) - 1)
    p0 = points[-1 - lookback]
    p1 = points[-1]
    if not p0:
        return 0.0
    delta_pct = (p1 - p0) / p0 * 100.0
    try:
        t0 = datetime.strptime(timestamps[-1 - lookback][:19], "%Y-%m-%d %H:%M:%S")
        t1 = datetime.strptime(timestamps[-1][:19], "%Y-%m-%d %H:%M:%S")
        hours = (t1 - t0).total_seconds() / 3600.0
        if 0.08 <= hours <= 48.0:
            return delta_pct / hours
    except (ValueError, IndexError):
        pass
    return delta_pct


def _candles_url(ticker: str, asset_type: str) -> str:
    base = config.MOEX_ISS_BASE.rstrip("/")
    if asset_type == "share":
        return f"{base}/engines/stock/markets/shares/boards/TQBR/securities/{ticker}/candles.json"
    if asset_type == "currency":
        return f"{base}/engines/currency/markets/selt/boards/CETS/securities/{ticker}/candles.json"
    return f"{base}/engines/stock/markets/index/securities/{ticker}/candles.json"


def _fetch_moex_candles(ticker: str, asset_type: str, days_back: int, interval: int) -> list[dict]:
    now = datetime.now()
    date_from = (now - timedelta(days=days_back)).strftime("%Y-%m-%d")
    date_till = now.strftime("%Y-%m-%d")

    url = _candles_url(ticker, asset_type)
    params = {
        "from": date_from,
        "till": date_till,
        "interval": str(interval),
        "iss.meta": "off",
        "candles.columns": "begin,open,high,low,close",
    }
    resp = _make_session().get(url, params=params, timeout=config.HTTP_TIMEOUT)
    resp.raise_for_status()
    payload = resp.json()

    block = payload.get("candles", {})
    columns = block.get("columns", [])
    rows = block.get("data", [])
    return [dict(zip(columns, row)) for row in rows if row]


def _build_chart_data(
    ticker: str,
    title: str,
    candles: list[dict],
    timeframe_label: str,
    exchange: str = "MOEX",
) -> MoexChartData:
    points = [float(c["close"]) for c in candles if c.get("close") is not None]
    timestamps = [str(c.get("begin", "")) for c in candles if c.get("close") is not None]
    open_price = float(candles[0]["open"] or points[0])
    last_price = points[-1]
    change_abs = last_price - open_price
    change_pct = (change_abs / open_price * 100.0) if open_price else 0.0

    highs = [float(c["high"]) for c in candles if c.get("high") is not None]
    lows = [float(c["low"]) for c in candles if c.get("low") is not None]
    high_price = max(highs) if highs else max(points)
    low_price = min(lows) if lows else min(points)

    last_ts = timestamps[-1]
    updated_at = last_ts[11:16] if len(last_ts) >= 16 and last_ts[11:16] != "00:00" else datetime.now().strftime("%H:%M")
    speed = _calc_speed_pct_per_hour(points, timestamps)

    return MoexChartData(
        ticker=ticker,
        title=title,
        timeframe_label=timeframe_label,
        last_price=last_price,
        open_price=open_price,
        change_abs=change_abs,
        change_pct=change_pct,
        high_price=high_price,
        low_price=low_price,
        points=points,
        timestamps=timestamps,
        updated_at=updated_at,
        speed_pct_per_hour=speed,
        exchange=exchange,
    )


def _fetch_yahoo_chart(ticker: str, title: str, exchange: str) -> MoexChartData | None:
    """Загрузка свечей мировых бирж (США, Китай SSE/SZSE, Гонконг HKEX, сырьё) через Yahoo Finance."""
    try:
        encoded = quote(ticker, safe="")
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{encoded}"
        resp = _make_session().get(
            url,
            params={"interval": "15m", "range": "5d"},
            timeout=config.HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        result = resp.json().get("chart", {}).get("result") or []
        if not result:
            return None
        node = result[0]
        raw_ts = node.get("timestamp") or []
        quote_block = (node.get("indicators", {}).get("quote") or [{}])[0]
        opens = quote_block.get("open") or []
        highs = quote_block.get("high") or []
        lows = quote_block.get("low") or []
        closes = quote_block.get("close") or []

        candles: list[dict] = []
        for idx, ts in enumerate(raw_ts):
            if idx >= len(closes) or closes[idx] is None:
                continue
            dt_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
            c_val = float(closes[idx])
            candles.append(
                {
                    "begin": dt_str,
                    "open": float(opens[idx]) if idx < len(opens) and opens[idx] is not None else c_val,
                    "high": float(highs[idx]) if idx < len(highs) and highs[idx] is not None else c_val,
                    "low": float(lows[idx]) if idx < len(lows) and lows[idx] is not None else c_val,
                    "close": c_val,
                }
            )
        if len(candles) < 3:
            return None

        last_day = candles[-1]["begin"][:10]
        day_candles = [c for c in candles if c["begin"][:10] == last_day]
        if len(day_candles) >= 5:
            label = "СЕГОДНЯ" if last_day == datetime.now().strftime("%Y-%m-%d") else f"{last_day[8:10]}.{last_day[5:7]}"
            return _build_chart_data(ticker, title, day_candles, label, exchange=exchange)
        return _build_chart_data(ticker, title, candles[-40:], "5 ДНЕЙ", exchange=exchange)
    except Exception as exc:
        logger.error("Ошибка загрузки Yahoo %s: %s", ticker, exc)
        return None


def _fetch_binance_chart(ticker: str, title: str, exchange: str = "BINANCE") -> MoexChartData | None:
    """Загрузка свечей криптовалют 24/7 через публичный API Binance."""
    try:
        url = "https://api.binance.com/api/v3/klines"
        resp = _make_session().get(
            url,
            params={"symbol": ticker.upper(), "interval": "15m", "limit": 48},
            timeout=config.HTTP_TIMEOUT,
        )
        resp.raise_for_status()
        rows = resp.json()
        if not isinstance(rows, list) or len(rows) < 3:
            return None
        candles: list[dict] = []
        for row in rows:
            dt_str = datetime.fromtimestamp(row[0] / 1000.0).strftime("%Y-%m-%d %H:%M:%S")
            candles.append(
                {
                    "begin": dt_str,
                    "open": float(row[1]),
                    "high": float(row[2]),
                    "low": float(row[3]),
                    "close": float(row[4]),
                }
            )
        return _build_chart_data(ticker, title, candles, "12Ч", exchange=exchange)
    except Exception as exc:
        logger.error("Ошибка загрузки Binance %s: %s", ticker, exc)
        return None


def fetch_moex_chart(
    ticker: str = config.MOEX_TICKER,
    title: str = config.MOEX_DISPLAY_TITLE,
    asset_type: str = config.MOEX_ASSET_TYPE,
    source: str | None = None,
    exchange: str | None = None,
) -> MoexChartData | None:
    """Универсальная загрузка свечей: MOEX, Yahoo Finance (CN/HK/US/Сырьё) или Binance."""
    if source is None or exchange is None:
        preset = next((p for p in config.TICKER_PRESETS if p["ticker"].upper() == ticker.upper()), None)
        if preset:
            source = source or preset.get("source", "moex")
            exchange = exchange or preset.get("exchange", "MOEX")
    source = source or "moex"
    exchange = exchange or ("MOEX" if source == "moex" else source.upper())

    if source == "yahoo":
        return _fetch_yahoo_chart(ticker, title, exchange)
    if source == "binance":
        return _fetch_binance_chart(ticker, title, exchange)

    try:
        candles_10m = _fetch_moex_candles(ticker, asset_type, days_back=4, interval=10)
        if candles_10m:
            last_day = str(candles_10m[-1]["begin"])[:10]
            day_candles = [c for c in candles_10m if str(c["begin"])[:10] == last_day]
            if len(day_candles) >= 6:
                label = "СЕГОДНЯ" if last_day == datetime.now().strftime("%Y-%m-%d") else f"{last_day[8:10]}.{last_day[5:7]}"
                return _build_chart_data(ticker, title, day_candles, label, exchange=exchange)
            if len(candles_10m) >= 6:
                return _build_chart_data(ticker, title, candles_10m[-48:], "ПОСЛ.", exchange=exchange)

        candles_1h = _fetch_moex_candles(ticker, asset_type, days_back=10, interval=60)
        if len(candles_1h) >= 4:
            return _build_chart_data(ticker, title, candles_1h[-40:], "5 ДНЕЙ", exchange=exchange)

        candles_1d = _fetch_moex_candles(ticker, asset_type, days_back=35, interval=24)
        if len(candles_1d) >= 3:
            return _build_chart_data(ticker, title, candles_1d, "1 МЕС", exchange=exchange)

        logger.warning("MOEX ISS вернул недостаточно свечей для %s", ticker)
        return None
    except Exception as exc:
        logger.error("Ошибка загрузки MOEX %s: %s", ticker, exc)
        return None


def fetch_market_board(preset: str = "moex", items: list[dict] | None = None) -> tuple[str, list[MoexChartData]]:
    """Загружает до 4 инструментов для карточки «Сводка 2×2» по выбранной бирже."""
    board_cfg = config.BOARD_PRESETS.get(preset, config.BOARD_PRESETS["moex"])
    board_title = board_cfg["title"]
    targets = items or board_cfg["items"]
    results: list[MoexChartData] = []
    for entry in targets[:4]:
        chart = fetch_moex_chart(
            ticker=entry["ticker"],
            title=entry.get("title", entry["ticker"]),
            asset_type=entry.get("type", "share"),
            source=entry.get("source", "moex"),
            exchange=entry.get("exchange", "MOEX"),
        )
        if chart:
            results.append(chart)
    return board_title, results


def mock_moex_chart() -> MoexChartData:
    """Тестовые данные IMOEX для режима --preview --mock."""
    base = 2812.4
    points = [
        round(base + i * 1.15 + math.sin(i * 0.45) * 14.0 + math.cos(i * 0.9) * 6.0, 2)
        for i in range(44)
    ]
    open_p = points[0]
    last_p = points[-1]
    return MoexChartData(
        ticker=config.MOEX_TICKER,
        title=config.MOEX_DISPLAY_TITLE,
        timeframe_label="СЕГОДНЯ",
        last_price=last_p,
        open_price=open_p,
        change_abs=last_p - open_p,
        change_pct=(last_p - open_p) / open_p * 100.0,
        high_price=max(points) + 4.2,
        low_price=min(points) - 3.8,
        points=points,
        timestamps=[f"2026-12-20 {10 + i // 6:02d}:{(i % 6) * 10:02d}:00" for i in range(len(points))],
        updated_at=datetime.now().strftime("%H:%M"),
        speed_pct_per_hour=0.48,
        exchange="MOEX",
    )


def mock_market_board() -> tuple[str, list[MoexChartData]]:
    """Тестовая сводка 2×2 для режима --preview --mock."""
    specs = [
        ("IMOEX", "IMOEX", 2176.8, +1.24, 0.4, "MOEX"),
        ("^GSPC", "S&P 500", 6042.5, +0.62, 0.7, "NYSE"),
        ("000001.SS", "上证指数", 3368.1, -0.45, 1.3, "SSE"),
        ("BTCUSDT", "BTC", 96420.0, +2.35, 2.0, "BINANCE"),
    ]
    out: list[MoexChartData] = []
    ts_now = datetime.now().strftime("%H:%M")
    for ticker, title, last_p, pct, phase, exch in specs:
        open_p = last_p / (1 + pct / 100.0)
        pts = [
            round(open_p + (last_p - open_p) * (i / 23.0) + math.sin(i * 0.5 + phase) * (last_p * 0.004), 3)
            for i in range(24)
        ]
        pts[-1] = last_p
        out.append(
            MoexChartData(
                ticker=ticker,
                title=title,
                timeframe_label="СЕГОДНЯ",
                last_price=last_p,
                open_price=open_p,
                change_abs=last_p - open_p,
                change_pct=pct,
                high_price=max(pts),
                low_price=min(pts),
                points=pts,
                timestamps=[ts_now] * len(pts),
                updated_at=ts_now,
                speed_pct_per_hour=round(pct * 0.35, 2),
                exchange=exch,
            )
        )
    return "GLOBAL MARKETS", out
