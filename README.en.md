**Language / Язык / 语言:** [Русский](README.md) | English | [中文](README.zh.md)

# SmallTV-Ultra Desktop App (Global Markets, News RU/中文/EN, Carousel, Alerts & Bull/Bear Pet)

Native Windows desktop app with an embedded **Edge WebView2** control panel, system tray icon, and Windows autostart for **GeekMagic SmallTV-Ultra** stock firmware (`Ultra-V9.0.54`, 240×240 IPS).

## Features

- **Embedded Browser Window + System Tray + Autostart** (`desktop_app.py`, `SmallTV-News.exe`) — closing the window minimizes silently to the tray; toggle Windows autostart right inside the app.
- **Global Exchanges (Zero API Keys)**: MOEX (`IMOEX`, `SBER`, `GAZP`, `CNY/RUB`), China/HK (`000001.SS`, `399001.SZ`, `^HSI`, `9988.HK`), US (`S&P 500`, `NASDAQ`, `NVDA`, `AAPL`), Crypto 24/7 (`BTC`, `ETH`, `SOL`, `TON`), Brent & Gold.
- **Smart Mode Carousel** — rotates automatically through `News → Chart → 2×2 Board → Bull/Bear Pet`.
- **Urgent Market Alerts** — pushes an instant alert card whenever the selected ticker moves faster than your `%/h` threshold.
- **Multi-Language Economy News (EN / 中文 / RU / Mix) + Keyword Filter** — include/exclude keywords directly in the UI.
- **Evolving Bull & Bear Tamagotchi** — reacts to your **selected ticker**, gains passive XP, and unlocks visual gear: `LV 2` Trader Shades, `LV 3` Gold Chain, `LV 5` Royal Crown.
- **Full RU / EN / 中文 Localization** for the UI, tray menu, and cube screens.

## Quick Start

- **Release `.exe`**: Download `SmallTV-News.exe` from GitHub **Releases** (or run `build_release.bat`) and launch directly.
- **From source (Python 3.10+)**: Double-click **`run.bat`** to install dependencies and launch the desktop window.
