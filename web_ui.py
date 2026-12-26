"""Веб-пульт SmallTV-Ultra v2.0: современный вкладчатый интерфейс + живая телеметрия RAM/TCP Turbo."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import threading
from urllib.parse import urlparse

import config

logger = logging.getLogger("smalltv.web")

HTML_PAGE = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SmallTV-Ultra v2.0 • Control Center</title>
<style>
  :root {
    --bg: #060a12;
    --surface: rgba(15, 23, 42, 0.86);
    --surface-2: rgba(30, 41, 59, 0.65);
    --border: rgba(148, 163, 184, 0.15);
    --text: #f1f5f9;
    --muted: #94a3b8;
    --accent: #38bdf8;
    --green: #22c55e;
    --red: #ef4444;
    --amber: #f59e0b;
    --pink: #f472b6;
    --violet: #a78bfa;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    background:
      radial-gradient(circle at 10% 0%, rgba(56,189,248,0.13), transparent 38%),
      radial-gradient(circle at 92% 8%, rgba(34,197,94,0.10), transparent 35%),
      var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 18px 22px;
  }
  .wrap { max-width: 1140px; margin: 0 auto; }
  header {
    display: flex; align-items: center; justify-content: space-between; gap: 14px;
    margin-bottom: 16px; flex-wrap: wrap;
    padding-bottom: 12px; border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand-badge {
    background: linear-gradient(135deg, #38bdf8, #22c55e);
    color: #04121f; font-weight: 800; font-size: 12px;
    padding: 4px 8px; border-radius: 8px; letter-spacing: 0.03em;
  }
  .brand h1 { margin: 0; font-size: 20px; letter-spacing: -0.02em; }
  .brand p { margin: 2px 0 0; color: var(--muted); font-size: 12px; }

  .telemetry { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .pill {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 11px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: var(--surface); border: 1px solid var(--border);
  }
  .pill.turbo { border-color: rgba(34,197,94,0.45); color: #86efac; background: rgba(34,197,94,0.11); }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
  .dot.ok { background: var(--green); box-shadow: 0 0 8px var(--green); }
  .dot.err { background: var(--red); box-shadow: 0 0 8px var(--red); }

  .lang-switch {
    display: inline-flex; background: var(--surface); border: 1px solid var(--border);
    border-radius: 999px; padding: 2px; gap: 2px;
  }
  .lang-switch button {
    padding: 4px 9px; border-radius: 999px; border: none;
    background: transparent; font-size: 11px; color: var(--muted);
  }
  .lang-switch button.active { background: var(--accent); color: #04121f; }

  .layout {
    display: grid;
    grid-template-columns: 296px 1fr;
    gap: 16px;
    align-items: start;
  }
  @media (max-width: 860px) { .layout { grid-template-columns: 1fr; } }

  .dock { display: grid; gap: 14px; }
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 16px;
    backdrop-filter: blur(12px);
  }
  .card h2 {
    margin: 0 0 12px; font-size: 14px; font-weight: 700;
    display: flex; align-items: center; justify-content: space-between;
  }
  .sub-note { font-size: 11px; color: var(--muted); font-weight: 500; }

  .preview-box {
    width: 240px; height: 240px; margin: 0 auto 10px;
    border-radius: 14px; overflow: hidden;
    background: #080d18; border: 2px solid #1e293b;
    box-shadow: 0 16px 36px rgba(0,0,0,0.5);
    display: flex; align-items: center; justify-content: center;
  }
  .preview-box img {
    width: 100%; height: 100%; object-fit: cover; display: block;
    image-rendering: pixelated;
  }
  .preview-caption {
    text-align: center; font-size: 12px; color: var(--muted);
    margin-bottom: 12px; min-height: 16px;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }

  button {
    cursor: pointer; border: 1px solid var(--border);
    background: var(--surface-2); color: var(--text);
    padding: 9px 12px; border-radius: 10px; font-size: 13px; font-weight: 600;
    transition: transform 0.08s ease, background 0.15s ease, border-color 0.15s ease;
  }
  button:hover { background: rgba(51, 65, 85, 0.9); border-color: rgba(148,163,184,0.35); }
  button:active { transform: translateY(1px); }
  button.primary { background: rgba(56,189,248,0.16); border-color: rgba(56,189,248,0.45); color: #bae6fd; }
  button.primary:hover { background: rgba(56,189,248,0.26); }
  button.active { background: var(--accent); border-color: var(--accent); color: #04121f; }
  button.green { background: rgba(34,197,94,0.16); border-color: rgba(34,197,94,0.45); color: #bbf7d0; }
  button.amber { background: rgba(245,158,11,0.16); border-color: rgba(245,158,11,0.45); color: #fde68a; }
  button.pink { background: rgba(244,114,182,0.16); border-color: rgba(244,114,182,0.45); color: #fbcfe8; }

  .quick-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .btn-row { display: flex; gap: 8px; flex-wrap: wrap; }

  .tabs {
    display: flex; gap: 6px; margin-bottom: 14px; flex-wrap: wrap;
    background: var(--surface); padding: 5px; border-radius: 13px; border: 1px solid var(--border);
  }
  .tabs button {
    flex: 1; min-width: 120px; border: none; background: transparent;
    color: var(--muted); padding: 8px 12px; border-radius: 9px; font-size: 13px;
  }
  .tabs button:hover { color: var(--text); background: rgba(255,255,255,0.04); }
  .tabs button.active { background: var(--accent); color: #04121f; font-weight: 700; }

  .tab-pane { display: none; gap: 14px; }
  .tab-pane.active { display: grid; }

  .modes { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
  @media (max-width: 640px) { .modes { grid-template-columns: 1fr 1fr; } }
  .mode-btn {
    padding: 12px 10px; text-align: left; display: flex; flex-direction: column; gap: 3px;
  }
  .mode-btn small { font-size: 11px; font-weight: 500; opacity: 0.72; }

  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  @media (max-width: 600px) { .form-grid { grid-template-columns: 1fr; } }
  label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 5px; }
  input, select, textarea {
    width: 100%; background: rgba(6, 10, 18, 0.85); color: var(--text);
    border: 1px solid var(--border); border-radius: 10px;
    padding: 8px 10px; font-size: 13px; font-family: inherit;
  }
  input[type="range"] { padding: 0; accent-color: var(--accent); }
  textarea { resize: vertical; min-height: 58px; }

  .checkbox-line { display: flex; align-items: center; gap: 8px; font-size: 13px; margin-top: 8px; }
  .checkbox-line input { width: auto; }

  .stat { margin-bottom: 9px; }
  .stat-top { display: flex; justify-content: space-between; font-size: 12px; margin-bottom: 4px; }
  .bar { height: 8px; border-radius: 99px; background: rgba(30,41,59,0.9); overflow: hidden; }
  .bar > span { display: block; height: 100%; border-radius: 99px; transition: width 0.3s ease; }
  .pet-badge {
    font-size: 11px; padding: 3px 9px; border-radius: 999px; font-weight: 700;
    background: rgba(56,189,248,0.16); color: #7dd3fc;
  }
  .perks { display: flex; gap: 6px; flex-wrap: wrap; margin: 4px 0 12px; }
  .perk {
    font-size: 11px; padding: 3px 9px; border-radius: 999px;
    border: 1px solid var(--border); color: var(--muted); opacity: 0.55;
  }
  .perk.unlocked { border-color: rgba(250,204,21,0.55); color: #fde047; background: rgba(250,204,21,0.12); opacity: 1; }

  .sys-stats {
    display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin-bottom: 12px;
  }
  @media (max-width: 680px) { .sys-stats { grid-template-columns: 1fr 1fr; } }
  .sys-box {
    background: rgba(6, 10, 18, 0.7); border: 1px solid var(--border);
    border-radius: 12px; padding: 10px 12px;
  }
  .sys-box .k { font-size: 11px; color: var(--muted); }
  .sys-box .v { font-size: 16px; font-weight: 700; margin-top: 3px; color: #f8fafc; }

  .logs {
    font-family: Consolas, "Cascadia Mono", monospace; font-size: 12px;
    background: rgba(4, 7, 14, 0.9); border: 1px solid var(--border);
    border-radius: 10px; padding: 10px; max-height: 220px; overflow-y: auto;
    line-height: 1.55; color: #cbd5e1;
  }
  .toast {
    position: fixed; bottom: 18px; right: 18px; z-index: 30;
    background: #0f172a; border: 1px solid rgba(56,189,248,0.55);
    color: #e0f2fe; padding: 10px 15px; border-radius: 12px;
    font-size: 13px; font-weight: 600; opacity: 0; pointer-events: none;
    transform: translateY(10px); transition: all 0.2s ease;
    box-shadow: 0 12px 28px rgba(0,0,0,0.45);
  }
  .toast.show { opacity: 1; transform: translateY(0); }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <span class="brand-badge">v2.0 RAM</span>
      <div>
        <h1 data-i18n="brandTitle">SmallTV-Ultra • Центр управления</h1>
        <p id="subtitle">Подключение…</p>
      </div>
    </div>
    <div class="telemetry">
      <div class="lang-switch" id="langSwitch">
        <button data-lang="ru" onclick="setUiLang('ru')">RU</button>
        <button data-lang="en" onclick="setUiLang('en')">EN</button>
        <button data-lang="zh" onclick="setUiLang('zh')">中文</button>
      </div>
      <div class="pill"><span class="dot" id="devDot"></span><span id="devStatus">—</span></div>
      <div class="pill turbo" id="transportPill">⚡ RAM Direct</div>
      <div class="pill" id="moexPill">—</div>
    </div>
  </header>

  <div class="layout">
    <!-- Левый док: живой экран кубика + мгновенные кнопки + яркость -->
    <div class="dock">
      <section class="card">
        <h2><span data-i18n="cardScreen">Экран кубика</span><span class="sub-note" id="previewLabel">—</span></h2>
        <div class="preview-box">
          <img id="previewImg" src="/api/preview" alt="SmallTV Preview">
        </div>
        <div class="preview-caption" id="previewMeta">—</div>
        <div class="quick-grid">
          <button class="green" data-i18n="btnWeatherNow" onclick="trigger('show_weather')">⛏ Погода MC</button>
          <button class="primary" data-i18n="btnRadarNow" onclick="trigger('show_radar')">📡 Радар</button>
          <button class="primary" data-i18n="btnChartNow" onclick="trigger('show_chart')">📈 График</button>
          <button class="primary" data-i18n="btnNewsNow" onclick="trigger('show_news')">📰 Новость</button>
          <button data-i18n="btnBoardNow" onclick="trigger('show_board')">📊 Сводка 2×2</button>
          <button data-i18n="btnPetNow" onclick="trigger('show_pet')">🐂 Питомец</button>
        </div>
      </section>

      <section class="card">
        <h2><span data-i18n="cardBrightness">Яркость экрана</span><span id="brtVal">80%</span></h2>
        <input type="range" id="brtRange" min="5" max="100" step="1" value="80"
               oninput="document.getElementById('brtVal').textContent=this.value+'%'"
               onchange="applyBrightness()">
        <div class="checkbox-line">
          <input type="checkbox" id="nightMode" onchange="applyBrightness()">
          <label for="nightMode" data-i18n="lblNightMode" style="margin:0;color:var(--text)">Ночной режим (00:00–08:00)</label>
        </div>
        <div class="checkbox-line">
          <input type="checkbox" id="autostartChk" onchange="toggleAutostart()">
          <label for="autostartChk" data-i18n="lblAutostart" style="margin:0;color:var(--text)">Автозапуск с Windows (в трей)</label>
        </div>
      </section>
    </div>

    <!-- Правая рабочая область со вкладками -->
    <div>
      <nav class="tabs" id="mainTabs">
        <button class="active" data-tab="overview" data-i18n="tabOverview" onclick="switchTab('overview')">Режимы и Экран</button>
        <button data-tab="feeds" data-i18n="tabFeeds" onclick="switchTab('feeds')">Погода, Биржи, Новости</button>
        <button data-tab="pet" data-i18n="tabPet" onclick="switchTab('pet')">Тамагочи</button>
        <button data-tab="system" data-i18n="tabSystem" onclick="switchTab('system')">Кубик и Журнал</button>
      </nav>

      <!-- ВКЛАДКА 1: РЕЖИМЫ И БЫСТРОЕ СООБЩЕНИЕ -->
      <div class="tab-pane active" id="pane-overview">
        <section class="card">
          <h2><span data-i18n="cardMode">Активный режим работы</span><span class="sub-note" id="nextNews">—</span></h2>
          <div class="modes">
            <button class="mode-btn" data-mode="weather" onclick="setMode('weather')">
              <span data-i18n="modeWeather">⛏ Погода Minecraft</span>
              <small data-i18n="modeWeatherSub">6 биомов, свет, хотбар</small>
            </button>
            <button class="mode-btn" data-mode="radar" onclick="setMode('radar')">
              <span data-i18n="modeRadar">📡 Радар осадков</span>
              <small data-i18n="modeRadarSub">Карта города и фронты</small>
            </button>
            <button class="mode-btn" data-mode="news_moex" onclick="setMode('news_moex')">
              <span data-i18n="modeNewsChart">📈 Новости + Биржа</span>
              <small data-i18n="modeNewsChartSub">График и выжимки RSS</small>
            </button>
            <button class="mode-btn" data-mode="carousel" onclick="setMode('carousel')">
              <span data-i18n="modeCarousel">🔄 Карусель</span>
              <small data-i18n="modeCarouselSub">Все экраны по кругу</small>
            </button>
            <button class="mode-btn" data-mode="board" onclick="setMode('board')">
              <span data-i18n="modeBoard">📊 Сводка 2×2</span>
              <small data-i18n="modeBoardSub">4 индекса на экране</small>
            </button>
            <button class="mode-btn" data-mode="pet" onclick="setMode('pet')">
              <span data-i18n="modePet">🐂 Тамагочи</span>
              <small data-i18n="modePetSub">Бык и Медведь живьём</small>
            </button>
            <button class="mode-btn" data-mode="pause" onclick="setMode('pause')" style="grid-column: 1 / -1">
              <span data-i18n="modePause">⏸ Пауза</span>
              <small data-i18n="modePauseSub">Удерживать текущий кадр</small>
            </button>
          </div>
        </section>

        <section class="card">
          <h2><span data-i18n="cardAlert">Отправить сообщение на экран кубика</span></h2>
          <div class="form-grid">
            <div>
              <label for="alertTitle" data-i18n="lblAlertTitle">Заголовок</label>
              <input id="alertTitle" placeholder="Перерыв / Встреча!">
            </div>
            <div>
              <label for="alertColor" data-i18n="lblAlertColor">Цвет акцента</label>
              <select id="alertColor">
                <option value="blue" data-i18n="colBlue">Синий</option>
                <option value="green" data-i18n="colGreen">Зелёный</option>
                <option value="amber" data-i18n="colAmber">Янтарный</option>
                <option value="red" data-i18n="colRed">Красный</option>
              </select>
            </div>
          </div>
          <label for="alertBody" data-i18n="lblAlertBody" style="margin-top:10px">Текст сообщения</label>
          <textarea id="alertBody" placeholder="Появится мгновенно на 30 секунд без записи во флеш…"></textarea>
          <div class="btn-row" style="margin-top:10px">
            <button class="primary" data-i18n="btnSendAlert" onclick="sendAlert()">Показать на кубике</button>
          </div>
        </section>
      </div>

      <!-- ВКЛАДКА 2: ПОГОДА, БИРЖИ, НОВОСТИ -->
      <div class="tab-pane" id="pane-feeds">
        <section class="card">
          <h2><span data-i18n="cardMarkets">Настройки погоды, бирж и новостей</span></h2>
          <div class="form-grid">
            <div>
              <label for="weatherCity" data-i18n="lblWeatherCity">Город для Minecraft-погоды и радара</label>
              <input id="weatherCity" placeholder="Новосибирск / Москва / Tokyo">
            </div>
            <div>
              <label for="tickerSel" data-i18n="lblTicker">Биржа и тикер для графика</label>
              <select id="tickerSel"></select>
            </div>
            <div>
              <label for="boardPreset" data-i18n="lblBoard">Регион «Сводки 2×2»</label>
              <select id="boardPreset">
                <option value="moex">Russia (MOEX)</option>
                <option value="china">China / HK (SSE / HKEX)</option>
                <option value="us">USA (S&amp;P 500, NASDAQ, NVDA, AAPL)</option>
                <option value="crypto">Crypto (Binance 24/7)</option>
                <option value="global">Global (RU + US + CN + BTC)</option>
              </select>
            </div>
            <div>
              <label for="newsLang" data-i18n="lblNewsLang">Язык новостей</label>
              <select id="newsLang">
                <option value="ru">Русский (Коммерсантъ, Ведомости, Лента)</option>
                <option value="zh">中文 (新浪财经, 新浪国际, 华尔街见闻)</option>
                <option value="en">English (CNBC, MarketWatch)</option>
                <option value="all">Mix (RU + 中文 + EN)</option>
              </select>
            </div>
            <div>
              <label for="newsInt" data-i18n="lblNewsInt">Интервал новостей (мин)</label>
              <input type="number" id="newsInt" min="1" max="180" value="15">
            </div>
            <div>
              <label for="newsDur" data-i18n="lblNewsDur">Показ новости (сек)</label>
              <input type="number" id="newsDur" min="8" max="120" value="25">
            </div>
            <div>
              <label for="carouselStep" data-i18n="lblCarouselStep">Шаг карусели (мин)</label>
              <input type="number" id="carouselStep" min="1" max="60" value="4">
            </div>
            <div>
              <label for="alertThr" data-i18n="lblAlertThr">Порог биржевого алерта (%/ч)</label>
              <input type="number" id="alertThr" min="0.2" max="20" step="0.1" value="1.5">
            </div>
            <div>
              <label for="newsInc" data-i18n="lblNewsInc">Фильтр новостей (включить слова)</label>
              <input id="newsInc" placeholder="ЦБ, ставка, нефть, BTC, NVDA">
            </div>
            <div>
              <label for="newsExc" data-i18n="lblNewsExc">Исключить слова</label>
              <input id="newsExc" placeholder="спорт, шоу">
            </div>
          </div>
          <div class="checkbox-line" style="margin-top:10px">
            <input type="checkbox" id="alertEnabled">
            <label for="alertEnabled" data-i18n="lblAlertEnabled" style="margin:0;color:var(--text)">Срочные биржевые алерты при резком движении цены</label>
          </div>
          <div class="btn-row" style="margin-top:14px">
            <button class="primary" data-i18n="btnSave" onclick="saveSettings()">Сохранить настройки</button>
          </div>
        </section>
      </div>

      <!-- ВКЛАДКА 3: ТАМАГОЧИ -->
      <div class="tab-pane" id="pane-pet">
        <section class="card">
          <h2>
            <span id="petTitle">МОЭКСИК • LV 1</span>
            <span class="pet-badge" id="petMood">—</span>
          </h2>
          <div class="form-grid" style="margin-bottom:8px">
            <div>
              <div class="stat">
                <div class="stat-top"><span data-i18n="statHunger">Сытость</span><span id="pHunger">0%</span></div>
                <div class="bar"><span id="bHunger" style="background:var(--amber);width:0%"></span></div>
              </div>
              <div class="stat">
                <div class="stat-top"><span data-i18n="statHappy">Настроение</span><span id="pHappy">0%</span></div>
                <div class="bar"><span id="bHappy" style="background:var(--pink);width:0%"></span></div>
              </div>
            </div>
            <div>
              <div class="stat">
                <div class="stat-top"><span data-i18n="statEnergy">Энергия</span><span id="pEnergy">0%</span></div>
                <div class="bar"><span id="bEnergy" style="background:var(--accent);width:0%"></span></div>
              </div>
              <div class="stat">
                <div class="stat-top"><span data-i18n="statXp">Опыт (XP)</span><span id="pXp">0 / 100</span></div>
                <div class="bar"><span id="bXp" style="background:var(--green);width:0%"></span></div>
              </div>
            </div>
          </div>
          <div class="perks">
            <span class="perk" id="perkGlasses" data-i18n="perkGlasses">LV 2 • Очки</span>
            <span class="perk" id="perkChain" data-i18n="perkChain">LV 3 • Золотая цепь</span>
            <span class="perk" id="perkCrown" data-i18n="perkCrown">LV 5 • Корона</span>
          </div>
          <div class="quick-grid" style="grid-template-columns: repeat(4, 1fr)">
            <button class="amber" data-i18n="btnFeed" onclick="petAction('feed')">Покормить</button>
            <button class="green" data-i18n="btnPlay" onclick="petAction('play')">Поиграть</button>
            <button class="pink" data-i18n="btnPet" onclick="petAction('pet')">Погладить</button>
            <button id="sleepBtn" onclick="petAction('sleep')">Спать</button>
          </div>
          <div class="form-grid" style="margin-top:12px">
            <div>
              <label for="petChar" data-i18n="lblPetChar">Персонаж</label>
              <select id="petChar" onchange="updatePetStyle()">
                <option value="auto" data-i18n="optCharAuto">Авто (Бык на + / Медведь на −)</option>
                <option value="bull" data-i18n="optCharBull">Всегда Бык</option>
                <option value="bear" data-i18n="optCharBear">Всегда Медведь</option>
              </select>
            </div>
            <div>
              <label for="petSpd" data-i18n="lblPetSpd">Скорость анимации</label>
              <select id="petSpd" onchange="updatePetStyle()">
                <option value="fast" data-i18n="optSpdFast">Быстро</option>
                <option value="normal" data-i18n="optSpdNormal">Средне</option>
                <option value="slow" data-i18n="optSpdSlow">Медленно</option>
              </select>
            </div>
          </div>
        </section>
      </div>

      <!-- ВКЛАДКА 4: КУБИК, ТЕЛЕМЕТРИЯ И ЛОГИ -->
      <div class="tab-pane" id="pane-system">
        <section class="card">
          <h2><span data-i18n="cardTelemetry">Телеметрия и подключение кубика</span></h2>
          <div class="sys-stats">
            <div class="sys-box"><div class="k">RAM (Heap)</div><div class="v" id="sysHeap">—</div></div>
            <div class="sys-box"><div class="k">LittleFS Free</div><div class="v" id="sysFlash">—</div></div>
            <div class="sys-box"><div class="k">Wi-Fi RSSI</div><div class="v" id="sysRssi">—</div></div>
            <div class="sys-box"><div class="k">Кадров в RAM</div><div class="v" id="sysFrames">0</div></div>
          </div>
          <div class="form-grid">
            <div>
              <label for="deviceUrl" data-i18n="lblDeviceUrl">IP-адрес кубика SmallTV</label>
              <input id="deviceUrl" placeholder="http://192.168.0.126">
            </div>
            <div>
              <label for="firmwareType" data-i18n="lblFirmwareType">Тип прошивки</label>
              <select id="firmwareType">
                <option value="open">GeekMagic Open Firmware (TCP Turbo + RGB565)</option>
                <option value="stock">Stock Ultra-V9.0.54</option>
              </select>
            </div>
            <div>
              <label for="apiToken" data-i18n="lblApiToken">API-токен (Open Firmware)</label>
              <input id="apiToken" placeholder="your_secure_token_here">
            </div>
            <div>
              <label for="nightBrt" data-i18n="lblNightBrt">Ночная яркость (%)</label>
              <input type="number" id="nightBrt" min="5" max="100" value="18">
            </div>
          </div>
          <div class="btn-row" style="margin-top:14px">
            <button class="primary" data-i18n="btnSave" onclick="saveSettings()">Сохранить настройки</button>
            <button data-i18n="btnCleanFlash" onclick="trigger('cleanup_flash')">🧹 Очистить старые GIF из флеша</button>
          </div>
        </section>

        <section class="card">
          <h2><span data-i18n="cardLogs">Журнал работы</span><span class="sub-note" id="lastUpdate">—</span></h2>
          <div class="logs" id="logs"></div>
        </section>
      </div>
    </div>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const I18N = {
  ru: {
    brandTitle: 'SmallTV-Ultra • Центр управления',
    online: 'Кубик онлайн', offline: 'Нет связи',
    tabOverview: 'Режимы и Экран', tabFeeds: 'Погода, Биржи, Новости', tabPet: 'Тамагочи', tabSystem: 'Кубик и Журнал',
    cardScreen: 'Экран кубика', btnWeatherNow: '⛏ Погода MC', btnRadarNow: '📡 Радар', btnChartNow: '📈 График',
    btnNewsNow: '📰 Новость', btnBoardNow: '📊 Сводка 2×2', btnPetNow: '🐂 Питомец',
    cardBrightness: 'Яркость экрана', lblNightMode: 'Ночной режим (00:00–08:00)', lblAutostart: 'Автозапуск с Windows (в трей)',
    cardMode: 'Активный режим работы',
    modeWeather: '⛏ Погода Minecraft', modeWeatherSub: '6 биомов, свет, хотбар',
    modeRadar: '📡 Радар осадков', modeRadarSub: 'Карта города и фронты',
    modeNewsChart: '📈 Новости + Биржа', modeNewsChartSub: 'График и выжимки RSS',
    modeCarousel: '🔄 Карусель', modeCarouselSub: 'Все экраны по кругу',
    modeBoard: '📊 Сводка 2×2', modeBoardSub: '4 индекса на экране',
    modePet: '🐂 Тамагочи', modePetSub: 'Бык и Медведь живьём',
    modePause: '⏸ Пауза', modePauseSub: 'Удерживать текущий кадр',
    cardAlert: 'Отправить сообщение на экран кубика', lblAlertTitle: 'Заголовок', lblAlertColor: 'Цвет акцента',
    colBlue: 'Синий', colGreen: 'Зелёный', colAmber: 'Янтарный', colRed: 'Красный',
    lblAlertBody: 'Текст сообщения', btnSendAlert: 'Показать на кубике',
    cardMarkets: 'Настройки погоды, бирж и новостей', lblWeatherCity: 'Город для Minecraft-погоды и радара',
    lblTicker: 'Биржа и тикер для графика', lblBoard: 'Регион «Сводки 2×2»',
    lblNewsLang: 'Язык новостей', lblNewsInt: 'Интервал новостей (мин)', lblNewsDur: 'Показ новости (сек)',
    lblCarouselStep: 'Шаг карусели (мин)', lblAlertThr: 'Порог биржевого алерта (%/ч)',
    lblNewsInc: 'Фильтр новостей (включить слова)', lblNewsExc: 'Исключить слова',
    lblAlertEnabled: 'Срочные биржевые алерты при резком движении цены', btnSave: 'Сохранить настройки',
    statHunger: 'Сытость', statHappy: 'Настроение', statEnergy: 'Энергия', statXp: 'Опыт (XP)',
    perkGlasses: 'LV 2 • Очки', perkChain: 'LV 3 • Золотая цепь', perkCrown: 'LV 5 • Корона',
    btnFeed: 'Покормить', btnPlay: 'Поиграть', btnPet: 'Погладить', btnSleep: 'Спать', btnWake: 'Разбудить',
    lblPetChar: 'Персонаж', optCharAuto: 'Авто (Бык на + / Медведь на −)', optCharBull: 'Всегда Бык', optCharBear: 'Всегда Медведь',
    lblPetSpd: 'Скорость анимации', optSpdFast: 'Быстро', optSpdNormal: 'Средне', optSpdSlow: 'Медленно',
    cardTelemetry: 'Телеметрия и подключение кубика', lblDeviceUrl: 'IP-адрес кубика SmallTV',
    lblFirmwareType: 'Тип прошивки', lblApiToken: 'API-токен (Open Firmware)', lblNightBrt: 'Ночная яркость (%)',
    btnCleanFlash: '🧹 Очистить старые GIF из флеша', cardLogs: 'Журнал работы',
    savedToast: 'Настройки сохранены', modeToast: 'Режим переключён', petStyleToast: 'Стиль питомца обновлён',
    brtOk: 'Яркость применена', enterText: 'Введите текст сообщения',
  },
  en: {
    brandTitle: 'SmallTV-Ultra • Control Center',
    online: 'Cube Online', offline: 'Offline',
    tabOverview: 'Modes & Screen', tabFeeds: 'Weather, Markets, News', tabPet: 'Tamagotchi', tabSystem: 'Device & Logs',
    cardScreen: 'Cube Screen', btnWeatherNow: '⛏ MC Weather', btnRadarNow: '📡 Radar', btnChartNow: '📈 Chart',
    btnNewsNow: '📰 News', btnBoardNow: '📊 2×2 Board', btnPetNow: '🐂 Pet',
    cardBrightness: 'Screen Brightness', lblNightMode: 'Night mode (00:00–08:00)', lblAutostart: 'Start with Windows (tray)',
    cardMode: 'Active Display Mode',
    modeWeather: '⛏ Minecraft Weather', modeWeatherSub: '6 biomes, daylight & HUD',
    modeRadar: '📡 Precip Radar', modeRadarSub: 'Live city map & fronts',
    modeNewsChart: '📈 News + Chart', modeNewsChartSub: 'Live market & RSS',
    modeCarousel: '🔄 Carousel', modeCarouselSub: 'Rotate all screens',
    modeBoard: '📊 2×2 Board', modeBoardSub: '4 tickers overview',
    modePet: '🐂 Tamagotchi', modePetSub: 'Live Bull & Bear',
    modePause: '⏸ Pause', modePauseSub: 'Hold current frame',
    cardAlert: 'Send Custom Alert to Cube', lblAlertTitle: 'Title', lblAlertColor: 'Accent Color',
    colBlue: 'Blue', colGreen: 'Green', colAmber: 'Amber', colRed: 'Red',
    lblAlertBody: 'Message', btnSendAlert: 'Show on Cube',
    cardMarkets: 'Weather, Markets & News Settings', lblWeatherCity: 'Minecraft Weather & Radar City',
    lblTicker: 'Exchange & Ticker', lblBoard: '2×2 Board Region',
    lblNewsLang: 'News Language', lblNewsInt: 'News Interval (min)', lblNewsDur: 'News Hold (sec)',
    lblCarouselStep: 'Carousel Step (min)', lblAlertThr: 'Alert Threshold (%/h)',
    lblNewsInc: 'Include Keywords', lblNewsExc: 'Exclude Keywords',
    lblAlertEnabled: 'Urgent alerts on sharp price moves', btnSave: 'Save Settings',
    statHunger: 'Hunger', statHappy: 'Mood', statEnergy: 'Energy', statXp: 'XP',
    perkGlasses: 'LV 2 • Shades', perkChain: 'LV 3 • Gold Chain', perkCrown: 'LV 5 • Crown',
    btnFeed: 'Feed', btnPlay: 'Play', btnPet: 'Pet', btnSleep: 'Sleep', btnWake: 'Wake Up',
    lblPetChar: 'Character', optCharAuto: 'Auto (Bull + / Bear −)', optCharBull: 'Always Bull', optCharBear: 'Always Bear',
    lblPetSpd: 'Animation Speed', optSpdFast: 'Fast', optSpdNormal: 'Normal', optSpdSlow: 'Slow',
    cardTelemetry: 'Cube Telemetry & Connection', lblDeviceUrl: 'SmallTV Device URL',
    lblFirmwareType: 'Firmware Type', lblApiToken: 'API Token (Open Firmware)', lblNightBrt: 'Night Brightness (%)',
    btnCleanFlash: '🧹 Clean Legacy GIFs from Flash', cardLogs: 'Activity Log',
    savedToast: 'Settings saved', modeToast: 'Mode switched', petStyleToast: 'Pet style updated',
    brtOk: 'Brightness updated', enterText: 'Enter a message first',
  },
  zh: {
    brandTitle: 'SmallTV-Ultra • 控制中心',
    online: '设备在线', offline: '连接断开',
    tabOverview: '模式与屏幕', tabFeeds: '天气 / 股市 / 新闻', tabPet: '电子宠物', tabSystem: '设备与日志',
    cardScreen: '实时屏幕预览', btnWeatherNow: '⛏ MC 天气', btnRadarNow: '📡 降水雷达', btnChartNow: '📈 实时行情',
    btnNewsNow: '📰 财经快讯', btnBoardNow: '📊 2×2 看板', btnPetNow: '🐂 宠物',
    cardBrightness: '屏幕亮度', lblNightMode: '夜间自动调暗 (00:00–08:00)', lblAutostart: '开机自启（最小化到托盘）',
    cardMode: '运行模式',
    modeWeather: '⛏ MC 像素天气', modeWeatherSub: '6种生态群系 + 日照条',
    modeRadar: '📡 实景降水雷达', modeRadarSub: '城市地图 + 降雨云团',
    modeNewsChart: '📈 新闻 + 行情', modeNewsChartSub: '走势与新闻轮播',
    modeCarousel: '🔄 全景轮播', modeCarouselSub: '自动循环全部画面',
    modeBoard: '📊 2×2 看板', modeBoardSub: '四宫格全球指数',
    modePet: '🐂 牛熊宠物', modePetSub: '实时互动电子宠物',
    modePause: '⏸ 暂停', modePauseSub: '保持当前画面',
    cardAlert: '发送自定义消息到屏幕', lblAlertTitle: '标题', lblAlertColor: '强调色',
    colBlue: '蓝色', colGreen: '绿色', colAmber: '琥珀色', colRed: '红色',
    lblAlertBody: '消息内容', btnSendAlert: '立即投屏',
    cardMarkets: '天气、股市与新闻设置', lblWeatherCity: 'MC 天气与雷达城市',
    lblTicker: '交易所与标的', lblBoard: '2×2 看板市场',
    lblNewsLang: '新闻语言', lblNewsInt: '新闻间隔 (分钟)', lblNewsDur: '新闻停留 (秒)',
    lblCarouselStep: '轮播间隔 (分钟)', lblAlertThr: '异动预警阈值 (%/时)',
    lblNewsInc: '包含关键词', lblNewsExc: '排除关键词',
    lblAlertEnabled: '开启行情急涨急跌弹窗预警', btnSave: '保存设置',
    statHunger: '饱食度', statHappy: '心情', statEnergy: '精力', statXp: '经验 (XP)',
    perkGlasses: 'LV 2 • 墨镜', perkChain: 'LV 3 • 金链', perkCrown: 'LV 5 • 皇冠',
    btnFeed: '喂食', btnPlay: '玩耍', btnPet: '抚摸', btnSleep: '睡觉', btnWake: '叫醒',
    lblPetChar: '角色', optCharAuto: '自动（涨=牛 / 跌=熊）', optCharBull: '始终显示牛', optCharBear: '始终显示熊',
    lblPetSpd: '动画速度', optSpdFast: '快', optSpdNormal: '中', optSpdSlow: '慢',
    cardTelemetry: '设备状态与连接设置', lblDeviceUrl: 'SmallTV 设备地址',
    lblFirmwareType: '固件类型', lblApiToken: 'API 令牌', lblNightBrt: '夜间亮度 (%)',
    btnCleanFlash: '🧹 清理闪存旧 GIF', cardLogs: '运行日志',
    savedToast: '设置已保存', modeToast: '模式已切换', petStyleToast: '宠物外观已更新',
    brtOk: '亮度已应用', enterText: '请输入消息内容',
  }
};

let uiLang = 'ru';
let lastPreviewVersion = -1;
let settingsHydrated = false;

function t(k) { return (I18N[uiLang] && I18N[uiLang][k]) || I18N.ru[k] || k; }

function switchTab(name) {
  document.querySelectorAll('#mainTabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.tab-pane').forEach(p => p.classList.toggle('active', p.id === 'pane-' + name));
}

function applyUiLang(lang) {
  uiLang = I18N[lang] ? lang : 'ru';
  document.documentElement.lang = uiLang;
  document.title = t('brandTitle');
  document.querySelectorAll('[data-i18n]').forEach(el => {
    const key = el.getAttribute('data-i18n');
    if (key) el.textContent = t(key);
  });
  document.querySelectorAll('#langSwitch button').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.lang === uiLang);
  });
}

async function setUiLang(lang) {
  applyUiLang(lang);
  await postJson('/api/settings', {ui_lang: lang});
  toast(t('savedToast'));
  refresh();
}

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(window._tt);
  window._tt = setTimeout(() => el.classList.remove('show'), 2100);
}

async function postJson(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body || {})
  });
  return res.json();
}

async function setMode(mode) {
  await postJson('/api/settings', {mode});
  toast(t('modeToast'));
  setTimeout(refresh, 150);
}

async function trigger(action) {
  const r = await postJson('/api/action', {action});
  toast(r.message || 'OK');
  setTimeout(refresh, 250);
}

async function petAction(action) {
  const r = await postJson('/api/pet', {action});
  toast(r.message || 'OK');
  setTimeout(refresh, 250);
}

async function updatePetStyle() {
  const pet_character = document.getElementById('petChar').value;
  const pet_speed = document.getElementById('petSpd').value;
  await postJson('/api/settings', {pet_character, pet_speed});
  toast(t('petStyleToast'));
}

async function applyBrightness() {
  const brightness = parseInt(document.getElementById('brtRange').value, 10);
  const night_mode = document.getElementById('nightMode').checked;
  await postJson('/api/brightness', {brightness, night_mode});
  toast(`${t('brtOk')} (${brightness}%)`);
}

async function toggleAutostart() {
  const autostart = document.getElementById('autostartChk').checked;
  await postJson('/api/settings', {autostart});
  toast(t('savedToast'));
}

async function saveSettings() {
  const payload = {
    device_url: document.getElementById('deviceUrl').value.trim(),
    firmware_type: document.getElementById('firmwareType').value,
    api_token: document.getElementById('apiToken').value.trim(),
    weather_city: document.getElementById('weatherCity').value.trim(),
    ticker: document.getElementById('tickerSel').value,
    board_preset: document.getElementById('boardPreset').value,
    news_lang: document.getElementById('newsLang').value,
    news_interval_min: parseInt(document.getElementById('newsInt').value, 10),
    news_display_sec: parseInt(document.getElementById('newsDur').value, 10),
    carousel_step_min: parseInt(document.getElementById('carouselStep').value, 10),
    night_brightness: parseInt(document.getElementById('nightBrt').value, 10),
    alert_threshold_pct: parseFloat(document.getElementById('alertThr').value),
    alert_enabled: document.getElementById('alertEnabled').checked,
    news_include: document.getElementById('newsInc').value,
    news_exclude: document.getElementById('newsExc').value,
    night_mode: document.getElementById('nightMode').checked,
    day_brightness: parseInt(document.getElementById('brtRange').value, 10),
  };
  await postJson('/api/settings', payload);
  toast(t('savedToast'));
  setTimeout(refresh, 200);
}

async function sendAlert() {
  const title = document.getElementById('alertTitle').value.trim();
  const body = document.getElementById('alertBody').value.trim();
  const color = document.getElementById('alertColor').value;
  if (!title && !body) { toast(t('enterText')); return; }
  const r = await postJson('/api/alert', {title, body, color});
  toast(r.message || 'OK');
  setTimeout(refresh, 250);
}

function hydrateSelect(presets, current) {
  const sel = document.getElementById('tickerSel');
  if (sel.options.length > 0) return;
  presets.forEach(p => {
    const opt = document.createElement('option');
    opt.value = p.ticker;
    opt.textContent = `${p.title} — ${p.label}`;
    sel.appendChild(opt);
  });
  sel.value = current;
}

async function refresh() {
  try {
    const res = await fetch('/api/status');
    const s = await res.json();

    if (!settingsHydrated) {
      applyUiLang(s.settings.ui_lang || 'ru');
      hydrateSelect(s.presets, s.settings.ticker);
      document.getElementById('tickerSel').value = s.settings.ticker;
      document.getElementById('boardPreset').value = s.settings.board_preset || 'moex';
      document.getElementById('newsLang').value = s.settings.news_lang || 'ru';
      document.getElementById('newsInt').value = s.settings.news_interval_min;
      document.getElementById('newsDur').value = s.settings.news_display_sec;
      document.getElementById('carouselStep').value = s.settings.carousel_step_min || 4;
      document.getElementById('nightBrt').value = s.settings.night_brightness;
      document.getElementById('alertThr').value = s.settings.alert_threshold_pct ?? 1.5;
      document.getElementById('alertEnabled').checked = s.settings.alert_enabled !== false;
      document.getElementById('deviceUrl').value = s.settings.device_url || s.device_url;
      document.getElementById('firmwareType').value = s.settings.firmware_type || 'open';
      document.getElementById('apiToken').value = s.settings.api_token || '';
      document.getElementById('weatherCity').value = s.settings.weather_city || '';
      document.getElementById('newsInc').value = s.settings.news_include || '';
      document.getElementById('newsExc').value = s.settings.news_exclude || '';
      document.getElementById('nightMode').checked = !!s.settings.night_mode;
      document.getElementById('autostartChk').checked = !!s.settings.autostart;
      document.getElementById('brtRange').value = s.settings.brightness;
      document.getElementById('brtVal').textContent = s.settings.brightness + '%';
      document.getElementById('petChar').value = s.settings.pet_character || 'auto';
      document.getElementById('petSpd').value = s.settings.pet_speed || 'fast';
      settingsHydrated = true;
    } else {
      hydrateSelect(s.presets, s.settings.ticker);
    }

    const sp = s.space || {};
    const upStr = sp.uptime_sec != null ? ` • Uptime ${Math.floor(sp.uptime_sec / 60)}m ${sp.uptime_sec % 60}s` : '';
    document.getElementById('subtitle').textContent = `${s.device_url}${upStr} • 0 Flash Writes`;

    const devDot = document.getElementById('devDot');
    devDot.className = 'dot ' + (s.online ? 'ok' : 'err');
    document.getElementById('devStatus').textContent = s.online ? t('online') : t('offline');

    const tp = document.getElementById('transportPill');
    if (s.transport === 'tcp_turbo') {
      tp.textContent = '⚡ TCP Turbo • 0 Flash';
      tp.className = 'pill turbo';
    } else if (s.transport === 'http_rgb565') {
      tp.textContent = '⚡ RAM RGB565 • 0 Flash';
      tp.className = 'pill turbo';
    } else if (s.transport === 'stock_http') {
      tp.textContent = 'Stock HTTP';
      tp.className = 'pill';
    } else {
      tp.textContent = 'Idle / Offline';
      tp.className = 'pill';
    }

    document.getElementById('sysHeap').textContent = sp.free_heap != null ? `${(sp.free_heap / 1024).toFixed(1)} KB` : '—';
    document.getElementById('sysFlash').textContent = sp.free != null ? `${Math.round(sp.free / 1024)} KB` : '—';
    document.getElementById('sysRssi').textContent = sp.rssi != null ? `${sp.rssi} dBm` : '—';
    document.getElementById('sysFrames').textContent = String(s.frames_streamed || 0);

    const mkt = s.market || s.imoex;
    const mp = document.getElementById('moexPill');
    if (mkt && mkt.last != null) {
      const sg = mkt.pct >= 0 ? '+' : '';
      const mTitle = mkt.title || s.settings.ticker_title || s.settings.ticker;
      mp.textContent = `${mTitle}: ${mkt.last.toFixed(1)} (${sg}${mkt.pct.toFixed(2)}%)`;
      mp.style.color = mkt.pct >= 0 ? '#4ade80' : '#f87171';
    } else {
      mp.textContent = `${s.settings.ticker_title || s.settings.ticker}: —`;
      mp.style.color = '';
    }

    document.querySelectorAll('[data-mode]').forEach(btn => {
      btn.classList.toggle('active', btn.dataset.mode === s.settings.mode);
    });
    document.getElementById('nextNews').textContent = s.next_news_text || '';

    const p = s.pet;
    document.getElementById('petTitle').textContent = `${p.name} • LV ${p.level}`;
    document.getElementById('petMood').textContent = p.mood_label;
    document.getElementById('pHunger').textContent = p.hunger + '%';
    document.getElementById('bHunger').style.width = p.hunger + '%';
    document.getElementById('pHappy').textContent = p.happy + '%';
    document.getElementById('bHappy').style.width = p.happy + '%';
    document.getElementById('pEnergy').textContent = p.energy + '%';
    document.getElementById('bEnergy').style.width = p.energy + '%';
    document.getElementById('pXp').textContent = `${p.xp} / ${p.xp_next}`;
    document.getElementById('bXp').style.width = Math.min(100, Math.round(p.xp / Math.max(1, p.xp_next) * 100)) + '%';
    document.getElementById('sleepBtn').textContent = p.sleeping ? t('btnWake') : t('btnSleep');

    const acc = new Set(p.accessories || []);
    document.getElementById('perkGlasses').classList.toggle('unlocked', acc.has('glasses'));
    document.getElementById('perkChain').classList.toggle('unlocked', acc.has('chain'));
    document.getElementById('perkCrown').classList.toggle('unlocked', acc.has('crown'));

    document.getElementById('previewLabel').textContent = s.preview_label || '—';
    document.getElementById('previewMeta').textContent = s.preview_meta || '—';
    if (s.preview_version !== lastPreviewVersion) {
      lastPreviewVersion = s.preview_version;
      document.getElementById('previewImg').src = '/api/preview?v=' + s.preview_version;
    }

    document.getElementById('logs').innerHTML = (s.logs || [])
      .map(line => line.replace(/&/g,'&amp;').replace(/</g,'&lt;'))
      .join('<br>');
    document.getElementById('lastUpdate').textContent = new Date().toLocaleTimeString('ru-RU');
  } catch (e) {}
}

refresh();
setInterval(refresh, 2000);
</script>
</body>
</html>
"""


def start_web_server(controller, host: str = config.WEB_HOST, port: int = config.WEB_PORT) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:
            return

        def _send_json(self, payload: dict, status: int = 200) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0:
                return {}
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return {}

        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                body = HTML_PAGE.encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if path == "/api/status":
                self._send_json(controller.get_status())
                return

            if path == "/api/preview":
                raw, mime = controller.get_preview()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(raw)
                return

            self._send_json({"error": "Not found"}, status=404)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            data = self._read_json()

            if path == "/api/window/show":
                ok = controller.request_show_window()
                self._send_json({"ok": ok})
                return

            if path == "/api/settings":
                updated = controller.update_settings(data)
                self._send_json({"ok": True, "settings": updated})
                return

            if path == "/api/action":
                action = str(data.get("action", ""))
                msg = controller.enqueue_action(action)
                self._send_json({"ok": True, "message": msg})
                return

            if path == "/api/pet":
                action = str(data.get("action", ""))
                snap = controller.pet_interact(action)
                self._send_json({"ok": True, "pet": snap, "message": snap.get("mood_label", "OK")})
                return

            if path == "/api/brightness":
                ok = controller.apply_brightness(
                    int(data.get("brightness", 80)),
                    night_mode=data.get("night_mode"),
                )
                self._send_json({"ok": ok})
                return

            if path == "/api/alert":
                title = str(data.get("title", ""))[:60]
                body = str(data.get("body", ""))[:180]
                color = str(data.get("color", "blue"))
                msg = controller.enqueue_alert(title, body, color)
                self._send_json({"ok": True, "message": msg})
                return

            self._send_json({"error": "Not found"}, status=404)

    try:
        server = ThreadingHTTPServer((host, port), Handler)
    except OSError:
        server = ThreadingHTTPServer((host, 0), Handler)
    actual_port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, name="WebControlServer", daemon=True)
    thread.start()
    logger.info("Веб-пульт v2.0 запущен: http://%s:%d", host, actual_port)
    return server
