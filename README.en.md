**Language / Язык / 语言:** [Русский](README.md) | English | [中文](README.zh.md)

# SmallTV-Ultra: Global Markets, News (RU / 中文 / EN), Bull & Bear Pet + Web Panel

Companion app for **GeekMagic SmallTV-Ultra** stock firmware (`Ultra-V9.0.54`, 240×240 IPS display) over local Wi-Fi — no custom flashing or API keys required.

## Features

- **Global Exchanges (Zero API Keys)**:
  - **Russia (MOEX)**: `IMOEX`, `RTSI`, `RGBITR`, `SBER`, `GAZP`, `LKOH`, `YDEX`, `CNY/RUB`.
  - **China & Hong Kong (SSE / SZSE / HKEX)**: Shanghai Composite (`000001.SS`), Shenzhen Component (`399001.SZ`), Hang Seng (`^HSI`), Alibaba (`9988.HK`).
  - **US Markets (NYSE / NASDAQ)**: `S&P 500`, `NASDAQ`, `NVDA`, `AAPL`.
  - **Crypto 24/7 & Commodities (Binance / ICE / COMEX)**: `BTC/USD`, `ETH/USD`, `SOL`, `TON`, `Brent`, `Gold`.
- **2×2 Market Board** (`board.jpg`) — 4 live sparklines on one screen (`MOEX`, `China/HK`, `US`, `Crypto`, `Global`).
- **Multi-Language Economy News** (`news.gif` with fade-in overlay over real photos):
  - **EN**: CNBC, MarketWatch (`▲ BULLISH` / `▼ BEARISH` / `● ECONOMY`).
  - **中文 (Chinese)**: 新浪财经, 新浪国际, 华尔街见闻 (`▲ 利好` / `▼ 利空` / `● 财经`, Microsoft YaHei CJK rendering).
  - **RU**: Kommersant, Vedomosti, Lenta, Interfax.
  - **Mix**: rotates across all languages.
- **Market Tamagotchi — Bull & Bear** (`pet.gif`):
  - Auto-switches between chibi **Bull** (`≥ 0%`) and **Bear** (`< 0%`), or locks to either character.
  - Large growth percentage, hourly market **SPEED** (`%/h`), `HUN / HAP / ENR` bars, XP & levels.
- **Local Web Control Panel** (`http://127.0.0.1:8000`) with **RU / EN / 中文** UI switching, live preview, mode switching, brightness & night mode, custom alert cards, and pet care.

## Quick Start (Windows)

1. Install Python 3.10+ (`winget install Python.Python.3.12`).
2. Set your SmallTV-Ultra IP address in `config.py` (`DEVICE_URL`).
3. Double-click **`run.bat`** — creates `.venv`, installs `Pillow` and `requests`, starts the loop, and opens `http://127.0.0.1:8000`.

```powershell
.\run.bat --preview        # Render previews for all modes into output/
.\run.bat --preview --mock # Offline preview with mock data
.\run.bat --check          # Test connection to SmallTV-Ultra
.\run.bat --once           # Run one News -> Chart cycle
.\run.bat --no-web         # Run without web control panel
```
