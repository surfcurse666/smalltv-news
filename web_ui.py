"""SmallTV-Ultra Studio v3.0 («Terminal & Toybox»): цифровой двойник кубика, Screen Studio, тесты источников и фильтруемые логи."""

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
<title>SmallTV-Ultra Studio • Terminal &amp; Toybox</title>
<style>
  :root {
    --bg: #070a10;
    --surface: #0e1420;
    --surface-2: #151e2e;
    --surface-3: #1b263b;
    --border: rgba(148, 163, 184, 0.14);
    --border-hi: rgba(56, 189, 248, 0.45);
    --text: #eef2f7;
    --muted: #8b9bb4;
    --accent: #38bdf8;
    --green: #22c55e;
    --red: #ef4444;
    --amber: #f59e0b;
    --pink: #f472b6;
    --mono: Consolas, "Cascadia Mono", ui-monospace, monospace;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: "Segoe UI", system-ui, -apple-system, sans-serif;
    background:
      radial-gradient(circle at 8% -5%, rgba(56,189,248,0.11), transparent 36%),
      radial-gradient(circle at 95% 5%, rgba(34,197,94,0.08), transparent 32%),
      var(--bg);
    color: var(--text);
    min-height: 100vh;
    padding: 14px 18px 24px;
  }
  .wrap { max-width: 1180px; margin: 0 auto; }

  /* ---------- COMPACT STUDIO HEADER ---------- */
  header {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 10px 14px; margin-bottom: 14px; flex-wrap: wrap;
    background: var(--surface); border: 1px solid var(--border); border-radius: 14px;
  }
  .h-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .logo-mark {
    width: 32px; height: 32px; border-radius: 9px; flex-shrink: 0;
    background: linear-gradient(135deg, #0ea5e9, #22c55e);
    display: grid; place-items: center; font-weight: 900; font-size: 13px; color: #04121f;
    box-shadow: 0 4px 14px rgba(14,165,233,0.3);
  }
  .h-title { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
  .h-title h1 { margin: 0; font-size: 16px; font-weight: 800; letter-spacing: -0.02em; }
  .ver-tag {
    font-family: var(--mono); font-size: 10px; font-weight: 700;
    padding: 2px 6px; border-radius: 6px;
    background: rgba(34,197,94,0.14); color: #86efac; border: 1px solid rgba(34,197,94,0.35);
  }
  .h-tele {
    font-family: var(--mono); font-size: 11px; color: var(--muted);
    margin-top: 2px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }
  .h-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

  .lang-seg {
    display: inline-flex; background: var(--bg); border: 1px solid var(--border);
    border-radius: 9px; padding: 2px; gap: 2px;
  }
  .lang-seg button {
    border: none; background: transparent; color: var(--muted);
    padding: 4px 8px; border-radius: 7px; font-size: 11px; font-weight: 700;
  }
  .lang-seg button.active { background: var(--accent); color: #04121f; }

  .status-pill {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 6px 10px; border-radius: 9px; font-size: 12px; font-weight: 600;
    background: var(--bg); border: 1px solid var(--border); cursor: default;
  }
  .dot { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
  .dot.ok { background: var(--green); box-shadow: 0 0 8px var(--green); }
  .dot.err { background: var(--red); box-shadow: 0 0 8px var(--red); }

  button {
    cursor: pointer; border: 1px solid var(--border);
    background: var(--surface-2); color: var(--text);
    padding: 7px 12px; border-radius: 9px; font-size: 12.5px; font-weight: 600;
    transition: all 0.12s ease;
  }
  button:hover { background: var(--surface-3); border-color: rgba(148,163,184,0.32); }
  button:active { transform: translateY(1px); }
  button.primary { background: rgba(56,189,248,0.16); border-color: var(--border-hi); color: #bae6fd; }
  button.primary:hover { background: rgba(56,189,248,0.26); }
  button.active { background: var(--accent); border-color: var(--accent); color: #04121f; }
  button.green { background: rgba(34,197,94,0.15); border-color: rgba(34,197,94,0.45); color: #bbf7d0; }
  button.amber { background: rgba(245,158,11,0.15); border-color: rgba(245,158,11,0.45); color: #fde68a; }
  button.pink { background: rgba(244,114,182,0.15); border-color: rgba(244,114,182,0.45); color: #fbcfe8; }
  button.danger { background: rgba(239,68,68,0.15); border-color: rgba(239,68,68,0.45); color: #fecaca; }
  button.dirty-glow {
    background: linear-gradient(135deg, #f59e0b, #fbbf24);
    border-color: #fde68a; color: #1c1002;
    box-shadow: 0 0 18px rgba(245,158,11,0.42);
  }
  button.sm { padding: 5px 9px; font-size: 11.5px; border-radius: 8px; }

  /* ---------- MAIN 2-COLUMN STUDIO GRID ---------- */
  .studio { display: grid; grid-template-columns: 292px 1fr; gap: 14px; align-items: start; }
  @media (max-width: 880px) { .studio { grid-template-columns: 1fr; } }

  /* ---------- LEFT COLUMN: DIGITAL TWIN ---------- */
  .twin-col { display: grid; gap: 12px; position: sticky; top: 14px; }
  .card {
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 14px; padding: 14px;
  }
  .card h2 {
    margin: 0 0 11px; font-size: 13px; font-weight: 700; color: #f8fafc;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .sub { font-size: 11px; color: var(--muted); font-weight: 500; }

  /* Hardware Cube Bezel */
  .cube-chassis {
    background: linear-gradient(145deg, #1a2334, #0b101a);
    border: 2px solid #26334a; border-radius: 20px;
    padding: 12px; margin: 0 auto 10px; width: 264px;
    box-shadow: 0 18px 40px rgba(0,0,0,0.55), inset 0 1px 0 rgba(255,255,255,0.08);
  }
  .cube-screen {
    position: relative; width: 236px; height: 236px; margin: 0 auto;
    border-radius: 12px; overflow: hidden; background: #05080f;
    border: 2px solid #04070d; cursor: pointer;
  }
  .cube-screen img {
    width: 100%; height: 100%; object-fit: cover; display: block;
    image-rendering: pixelated;
  }
  .inspector-layer {
    position: absolute; inset: 0; display: none; pointer-events: none;
    background:
      linear-gradient(rgba(56,189,248,0.16) 1px, transparent 1px),
      linear-gradient(90deg, rgba(56,189,248,0.16) 1px, transparent 1px);
    background-size: 24px 24px;
  }
  .inspector-layer.on { display: block; }
  .inspector-badge {
    position: absolute; bottom: 6px; left: 6px; right: 6px;
    background: rgba(6, 10, 18, 0.86); border: 1px solid rgba(56,189,248,0.5);
    border-radius: 7px; padding: 4px 7px;
    font-family: var(--mono); font-size: 10px; color: #bae6fd;
  }
  .twin-tools { display: flex; gap: 6px; margin-bottom: 10px; }
  .twin-tools button { flex: 1; font-size: 11px; padding: 6px 8px; }

  /* Mini Timeline */
  .timeline-box {
    background: var(--bg); border: 1px solid var(--border);
    border-radius: 10px; padding: 8px 10px;
  }
  .tl-top { display: flex; justify-content: space-between; font-size: 11px; margin-bottom: 5px; }
  .tl-bar { height: 5px; border-radius: 99px; background: var(--surface-2); overflow: hidden; }
  .tl-bar > span { display: block; height: 100%; background: linear-gradient(90deg, #38bdf8, #22c55e); transition: width 0.4s ease; }

  .brt-presets { display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; margin-top: 9px; }
  .brt-presets button { padding: 5px; font-size: 11px; }

  /* ---------- RIGHT COLUMN: 5-TAB WORKSPACE ---------- */
  .nav-tabs {
    display: flex; gap: 5px; margin-bottom: 12px; flex-wrap: wrap;
    background: var(--surface); border: 1px solid var(--border);
    padding: 5px; border-radius: 12px;
  }
  .nav-tabs button {
    flex: 1; min-width: 108px; border: none; background: transparent;
    color: var(--muted); padding: 8px 10px; border-radius: 8px; font-size: 12.5px;
  }
  .nav-tabs button:hover { color: var(--text); background: rgba(255,255,255,0.04); }
  .nav-tabs button.active { background: var(--accent); color: #04121f; font-weight: 700; }

  .pane { display: none; gap: 12px; }
  .pane.active { display: grid; }

  /* Mode Cards */
  .modes { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }
  @media (max-width: 640px) { .modes { grid-template-columns: 1fr 1fr; } }
  .mode-btn {
    padding: 11px 10px; text-align: left; display: flex; flex-direction: column; gap: 3px;
  }
  .mode-btn small { font-size: 11px; font-weight: 500; opacity: 0.72; }

  .instant-strip { display: flex; gap: 7px; flex-wrap: wrap; }
  .instant-strip button { flex: 1; min-width: 105px; }

  /* Screen Studio Drag-and-Drop Carousel */
  .carousel-list { display: grid; grid-template-columns: repeat(3, 1fr); gap: 9px; }
  @media (max-width: 680px) { .carousel-list { grid-template-columns: 1fr 1fr; } }
  .slide-card {
    background: var(--bg); border: 1px solid var(--border); border-radius: 11px;
    padding: 8px; display: flex; flex-direction: column; gap: 6px;
    cursor: grab; transition: border-color 0.15s, opacity 0.15s;
  }
  .slide-card.dragging { opacity: 0.45; border-color: var(--accent); }
  .slide-card.off { opacity: 0.48; }
  .slide-thumb {
    width: 100%; aspect-ratio: 1; border-radius: 8px; overflow: hidden;
    background: #060911; border: 1px solid var(--border);
  }
  .slide-thumb img { width: 100%; height: 100%; object-fit: cover; image-rendering: pixelated; }
  .slide-head { display: flex; align-items: center; justify-content: space-between; font-size: 12px; font-weight: 700; }
  .slide-actions { display: flex; gap: 4px; align-items: center; }
  .slide-actions button { padding: 3px 6px; font-size: 10px; }

  /* Form & Context Helpers */
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 11px; }
  @media (max-width: 600px) { .form-grid { grid-template-columns: 1fr; } }
  label { display: block; font-size: 11.5px; color: var(--muted); margin-bottom: 4px; }
  .hint { font-size: 10.5px; color: #64748b; margin-top: 4px; line-height: 1.35; }
  input, select, textarea {
    width: 100%; background: var(--bg); color: var(--text);
    border: 1px solid var(--border); border-radius: 9px;
    padding: 7px 10px; font-size: 12.5px; font-family: inherit;
  }
  input:focus, select:focus, textarea:focus { outline: none; border-color: var(--border-hi); }
  input[type="range"] { padding: 0; accent-color: var(--accent); }
  textarea { resize: vertical; min-height: 56px; }
  .chk-row { display: flex; align-items: center; gap: 8px; font-size: 12.5px; margin-top: 8px; }
  .chk-row input { width: auto; }

  .test-out {
    margin-top: 8px; padding: 7px 10px; border-radius: 8px; font-family: var(--mono);
    font-size: 11px; background: var(--bg); border: 1px solid var(--border);
    color: var(--muted); display: none;
  }
  .test-out.show { display: block; }
  .test-out.ok { border-color: rgba(34,197,94,0.4); color: #86efac; }
  .test-out.err { border-color: rgba(239,68,68,0.4); color: #fca5a5; }

  .chip-row { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 6px; }
  .chip {
    font-size: 11px; padding: 3px 9px; border-radius: 999px;
    background: var(--surface-2); border: 1px solid var(--border); color: var(--muted); cursor: pointer;
  }
  .chip:hover { color: var(--text); border-color: var(--border-hi); }

  /* News Feeds Manager */
  .feed-list { display: grid; gap: 6px; margin-top: 8px; }
  .feed-row {
    display: flex; align-items: center; gap: 8px; padding: 6px 9px;
    background: var(--bg); border: 1px solid var(--border); border-radius: 9px; font-size: 12px;
  }
  .feed-row.dim { opacity: 0.48; }
  .feed-row input[type="checkbox"] { width: auto; flex-shrink: 0; }
  .feed-badge {
    font-family: var(--mono); font-size: 10px; font-weight: 700; text-transform: uppercase;
    padding: 1px 5px; border-radius: 5px; background: var(--surface-2); color: var(--accent); flex-shrink: 0;
  }
  .feed-meta { min-width: 0; flex: 1; }
  .feed-name { font-weight: 700; color: var(--text); }
  .feed-url { font-family: var(--mono); font-size: 10.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .add-feed-grid { display: grid; grid-template-columns: 140px 1fr 74px auto auto; gap: 6px; margin-top: 10px; }
  @media (max-width: 720px) { .add-feed-grid { grid-template-columns: 1fr 1fr; } }

  /* Pet Lab */
  .stat { margin-bottom: 8px; }
  .stat-top { display: flex; justify-content: space-between; font-size: 11.5px; margin-bottom: 3px; }
  .bar { height: 7px; border-radius: 99px; background: var(--bg); overflow: hidden; }
  .bar > span { display: block; height: 100%; border-radius: 99px; transition: width 0.3s ease; }
  .wardrobe { display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; margin: 10px 0 12px; }
  .slot-item {
    background: var(--bg); border: 1px solid var(--border); border-radius: 10px;
    padding: 8px; text-align: center; opacity: 0.5;
  }
  .slot-item.unlocked { opacity: 1; border-color: rgba(250,204,21,0.55); background: rgba(250,204,21,0.08); }
  .slot-item .ico { font-size: 18px; }
  .slot-item .nm { font-size: 11px; font-weight: 700; margin-top: 2px; }
  .slot-item .lv { font-size: 10px; color: var(--muted); }

  /* Telemetry & Filterable Logs */
  .tele-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; margin-bottom: 12px; }
  @media (max-width: 680px) { .tele-grid { grid-template-columns: 1fr 1fr; } }
  .tele-box {
    background: var(--bg); border: 1px solid var(--border); border-radius: 10px; padding: 9px 11px;
  }
  .tele-box .k { font-size: 10.5px; color: var(--muted); }
  .tele-box .v { font-family: var(--mono); font-size: 15px; font-weight: 700; margin-top: 2px; }

  .log-controls { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; margin-bottom: 8px; }
  .log-controls input { flex: 1; min-width: 140px; padding: 5px 9px; font-size: 12px; }
  .logs {
    font-family: var(--mono); font-size: 11.5px; background: #05080f;
    border: 1px solid var(--border); border-radius: 10px; padding: 10px;
    max-height: 230px; overflow-y: auto; line-height: 1.55; color: #cbd5e1;
  }
  .log-err { color: #f87171; }
  .log-warn { color: #fbbf24; }
  .log-info { color: #cbd5e1; }

  /* Unsaved Changes Floating Bar */
  .unsaved-bar {
    position: fixed; bottom: 16px; left: 50%; transform: translateX(-50%) translateY(80px);
    background: #171c28; border: 1px solid rgba(245,158,11,0.65);
    padding: 9px 14px; border-radius: 12px; z-index: 40;
    display: flex; align-items: center; gap: 12px;
    box-shadow: 0 14px 36px rgba(0,0,0,0.6);
    opacity: 0; pointer-events: none; transition: all 0.2s ease;
  }
  .unsaved-bar.show { opacity: 1; pointer-events: auto; transform: translateX(-50%) translateY(0); }

  /* Slide-Over Message Drawer */
  .drawer-backdrop {
    position: fixed; inset: 0; background: rgba(2, 6, 14, 0.72);
    z-index: 50; display: none; justify-content: flex-end;
  }
  .drawer-backdrop.open { display: flex; }
  .drawer {
    width: 390px; max-width: 96vw; height: 100%; background: var(--surface);
    border-left: 1px solid var(--border); padding: 18px; overflow-y: auto;
    display: flex; flex-direction: column; gap: 12px;
  }
  .drawer-preview {
    width: 220px; height: 220px; margin: 0 auto; border-radius: 12px;
    overflow: hidden; border: 2px solid #26334a; background: #05080f;
  }
  .drawer-preview img { width: 100%; height: 100%; object-fit: cover; image-rendering: pixelated; }

  .toast {
    position: fixed; bottom: 16px; right: 16px; z-index: 60;
    background: #0f172a; border: 1px solid var(--border-hi);
    color: #e0f2fe; padding: 9px 14px; border-radius: 10px;
    font-size: 12.5px; font-weight: 600; opacity: 0; pointer-events: none;
    transform: translateY(10px); transition: all 0.2s ease;
  }
  .toast.show { opacity: 1; transform: translateY(0); }
</style>
</head>
<body>
<div class="wrap">
  <!-- КОМПАКТНАЯ ШАПКА -->
  <header>
    <div class="h-left">
      <div class="logo-mark">STV</div>
      <div style="min-width:0">
        <div class="h-title">
          <h1 data-i18n="brandTitle">SmallTV-Ultra Studio</h1>
          <span class="ver-tag">v3.0 RAM</span>
        </div>
        <div class="h-tele" id="headerTele">Подключение…</div>
      </div>
    </div>
    <div class="h-right">
      <div class="lang-seg" id="langSwitch">
        <button data-lang="ru" onclick="setUiLang('ru')">RU</button>
        <button data-lang="en" onclick="setUiLang('en')">EN</button>
        <button data-lang="zh" onclick="setUiLang('zh')">中文</button>
      </div>
      <div class="status-pill" id="statusPill" title="—">
        <span class="dot" id="devDot"></span><span id="devStatus">—</span>
      </div>
      <button id="airToggleBtn" onclick="togglePauseAir()">⏸ Пауза</button>
      <button class="primary" data-i18n="btnOpenMsg" onclick="openMsgDrawer()">💬 Сообщение</button>
    </div>
  </header>

  <div class="studio">
    <!-- ЛЕВАЯ КОЛОНКА: ЦИФРОВОЙ ДВОЙНИК КУБИКА -->
    <aside class="twin-col">
      <section class="card">
        <h2>
          <span data-i18n="twinTitle">Двойник кубика</span>
          <span class="sub" id="previewLabel">—</span>
        </h2>
        <div class="cube-chassis">
          <div class="cube-screen" title="Клик — принудительно обновить экран" onclick="forceRefreshActive()">
            <img id="previewImg" src="/api/preview" alt="SmallTV Screen">
            <div class="inspector-layer" id="inspectorLayer">
              <div class="inspector-badge" id="inspectorInfo">240×240 RGB565 · TCP Turbo</div>
            </div>
          </div>
        </div>
        <div class="twin-tools">
          <button id="inspectorBtn" onclick="toggleInspector()">🔍 Инспектор</button>
          <button onclick="downloadSnapshot()">📸 Снимок</button>
        </div>
        <div class="timeline-box">
          <div class="tl-top">
            <span id="tlKind">Эфир: —</span>
            <span id="tlCountdown" style="font-family:var(--mono);color:var(--accent)">—</span>
          </div>
          <div class="tl-bar"><span id="tlProgress" style="width:0%"></span></div>
        </div>
      </section>

      <section class="card">
        <h2><span data-i18n="cardBrightness">Яркость</span><span id="brtVal" style="font-family:var(--mono)">80%</span></h2>
        <input type="range" id="brtRange" min="5" max="100" step="1" value="80"
               oninput="document.getElementById('brtVal').textContent=this.value+'%'"
               onchange="applyBrightness()">
        <div class="brt-presets">
          <button id="brtAutoBtn" onclick="setBrtPreset('auto')">🌗 Авто</button>
          <button onclick="setBrtPreset('day')">☀ День</button>
          <button onclick="setBrtPreset('night')">🌙 Ночь</button>
        </div>
        <div class="chk-row">
          <input type="checkbox" id="autostartChk" onchange="toggleAutostart()">
          <label for="autostartChk" data-i18n="lblAutostart" style="margin:0;color:var(--text)">Автозапуск с Windows (в трей)</label>
        </div>
      </section>
    </aside>

    <!-- ПРАВАЯ ОБЛАСТЬ: 5 РАЗДЕЛОВ STUDIO -->
    <main>
      <nav class="nav-tabs" id="mainTabs">
        <button class="active" data-tab="overview" data-i18n="tabOverview" onclick="switchTab('overview')">Обзор</button>
        <button data-tab="screens" data-i18n="tabScreens" onclick="switchTab('screens')">Экраны</button>
        <button data-tab="sources" data-i18n="tabSources" onclick="switchTab('sources')">Источники</button>
        <button data-tab="pet" data-i18n="tabPet" onclick="switchTab('pet')">Тамагочи</button>
        <button data-tab="device" data-i18n="tabDevice" onclick="switchTab('device')">Устройство и Лог</button>
      </nav>

      <!-- 1. ОБЗОР (LIVE DECK) -->
      <div class="pane active" id="pane-overview">
        <section class="card">
          <h2><span data-i18n="cardMode">Постоянный режим эфира</span><span class="sub" id="nextNews">—</span></h2>
          <div class="modes">
            <button class="mode-btn" data-mode="weather" onclick="setMode('weather')">
              <span data-i18n="modeWeather">⛏ Погода Minecraft</span>
              <small data-i18n="modeWeatherSub">6 бесшовных биомов + свет</small>
            </button>
            <button class="mode-btn" data-mode="radar" onclick="setMode('radar')">
              <span data-i18n="modeRadar">🌬 Радар Windy</span>
              <small data-i18n="modeRadarSub">Карта + потоки ветра</small>
            </button>
            <button class="mode-btn" data-mode="carousel" onclick="setMode('carousel')">
              <span data-i18n="modeCarousel">🔄 Карусель</span>
              <small data-i18n="modeCarouselSub">Настраивается в «Экранах»</small>
            </button>
            <button class="mode-btn" data-mode="news_moex" onclick="setMode('news_moex')">
              <span data-i18n="modeNewsChart">📈 Новости + Биржа</span>
              <small data-i18n="modeNewsChartSub">График и выжимки RSS</small>
            </button>
            <button class="mode-btn" data-mode="board" onclick="setMode('board')">
              <span data-i18n="modeBoard">📊 Сводка 2×2</span>
              <small data-i18n="modeBoardSub">4 тикера одновременно</small>
            </button>
            <button class="mode-btn" data-mode="pet" onclick="setMode('pet')">
              <span data-i18n="modePet">🐂 Тамагочи</span>
              <small data-i18n="modePetSub">Живой Бык / Медведь</small>
            </button>
          </div>
        </section>

        <section class="card">
          <h2><span>⚡ Мгновенный показ (временно, без смены конфига)</span><span class="sub">0 записей во флеш</span></h2>
          <div class="instant-strip">
            <button class="green" onclick="trigger('show_weather')">⛏ Погода</button>
            <button class="primary" onclick="trigger('show_radar')">🌬 Радар</button>
            <button class="primary" onclick="trigger('show_chart')">📈 График</button>
            <button class="primary" onclick="trigger('show_news')">📰 Новость</button>
            <button onclick="trigger('show_board')">📊 Сводка 2×2</button>
            <button onclick="trigger('show_pet')">🐂 Питомец</button>
          </div>
        </section>

        <section class="card">
          <h2><span>🌗 Расписание яркости и состояние</span><span class="sub" id="moexPill">—</span></h2>
          <div class="form-grid">
            <div>
              <label for="nightStart">Начало ночного режима (час)</label>
              <input type="number" id="nightStart" min="0" max="23" value="0" oninput="markDirty()">
            </div>
            <div>
              <label for="nightEnd">Конец ночного режима (час)</label>
              <input type="number" id="nightEnd" min="0" max="23" value="8" oninput="markDirty()">
            </div>
            <div>
              <label for="dayBrt">Дневная яркость (%)</label>
              <input type="number" id="dayBrt" min="5" max="100" value="80" oninput="markDirty()">
            </div>
            <div>
              <label for="nightBrt">Ночная яркость (%)</label>
              <input type="number" id="nightBrt" min="5" max="100" value="18" oninput="markDirty()">
            </div>
          </div>
          <div class="chk-row">
            <input type="checkbox" id="nightMode" onchange="markDirty()">
            <label for="nightMode" style="margin:0;color:var(--text)">Включить автоматический ночной режим по расписанию</label>
          </div>
        </section>
      </div>

      <!-- 2. ЭКРАНЫ (SCREEN STUDIO) -->
      <div class="pane" id="pane-screens">
        <section class="card">
          <h2><span>🎛 Редактор карусели (перетащите карточки для порядка)</span><span class="sub">Drag &amp; Drop</span></h2>
          <div class="carousel-list" id="carouselGrid"></div>
          <div class="form-grid" style="margin-top:12px">
            <div>
              <label for="carouselStep">Длительность шага карусели (мин)</label>
              <input type="number" id="carouselStep" min="1" max="60" value="4" oninput="markDirty()">
              <div class="hint">Например, 3 мин -> полная смена 6 экранов за 18 минут. Анимации идут напрямую в RAM без износа флеша.</div>
            </div>
            <div>
              <label for="newsDur">Удержание экрана новости (сек)</label>
              <input type="number" id="newsDur" min="8" max="120" value="25" oninput="markDirty()">
              <div class="hint">Новость плавно проявляется 1 раз и замирает для чтения на указанное время.</div>
            </div>
          </div>
        </section>

        <section class="card">
          <h2><span>💬 Быстрый баннер / Toast-оверлей</span><span class="sub">С предпросмотром поверх кадра</span></h2>
          <p class="sub" style="margin:0 0 10px">Откройте шторку сообщений, чтобы наложить уведомление поверх текущего экрана или отправить полноэкранную карточку.</p>
          <button class="primary" onclick="openMsgDrawer()">Открыть конструктор сообщения →</button>
        </section>
      </div>

      <!-- 3. ИСТОЧНИКИ (FEEDS & MARKET) -->
      <div class="pane" id="pane-sources">
        <section class="card">
          <h2>
            <span>⛏ Погода и Windy-Радар (Open-Meteo + ESRI Topo)</span>
            <button class="sm primary" onclick="testSource('weather')">🔍 Проверить источник</button>
          </h2>
          <div class="form-grid">
            <div>
              <label for="weatherCity">Город (на любом языке)</label>
              <input id="weatherCity" placeholder="Новосибирск / Moscow / Athens" oninput="markDirty()">
              <div class="hint">Координаты, восход/закат и реальная карта рельефа подтягиваются автоматически.</div>
            </div>
          </div>
          <div class="test-out" id="test-weather"></div>
        </section>

        <section class="card">
          <h2>
            <span>📈 Биржи, тикеры и алерты</span>
            <button class="sm primary" onclick="testSource('market')">🔍 Проверить источник</button>
          </h2>
          <div class="form-grid">
            <div>
              <label for="tickerSel">Основной тикер (График и Тамагочи)</label>
              <select id="tickerSel" onchange="markDirty()"></select>
            </div>
            <div>
              <label for="boardPreset">Регион «Сводки 2×2»</label>
              <select id="boardPreset" onchange="markDirty()">
                <option value="moex">Russia (MOEX)</option>
                <option value="china">China / HK (SSE / HKEX)</option>
                <option value="us">USA (S&amp;P 500, NASDAQ, NVDA, AAPL)</option>
                <option value="crypto">Crypto (Binance 24/7)</option>
                <option value="global">Global (RU + US + CN + BTC)</option>
              </select>
            </div>
            <div>
              <label for="alertThr">Порог срочного алерта (%/ч)</label>
              <input type="number" id="alertThr" min="0.2" max="20" step="0.1" value="1.5" oninput="markDirty()">
              <div class="hint">При скорости движения выше 1.5%/ч кубик сразу покажет предупреждение на 25 с (не чаще раза в 30 мин).</div>
            </div>
            <div style="display:flex;align-items:center">
              <div class="chk-row" style="margin:0">
                <input type="checkbox" id="alertEnabled" onchange="markDirty()">
                <label for="alertEnabled" style="margin:0;color:var(--text)">Включить срочные биржевые алерты</label>
              </div>
            </div>
          </div>
          <div class="test-out" id="test-market"></div>
        </section>

        <section class="card">
          <h2>
            <span>📰 Новости и умные фильтры</span>
            <button class="sm primary" onclick="testSource('news')">🔍 Проверить источник</button>
          </h2>
          <div class="form-grid">
            <div>
              <label for="newsLang">Язык и лента новостей</label>
              <select id="newsLang" onchange="markDirty(); renderNewsFeeds();">
                <option value="ru">Русский (RU)</option>
                <option value="zh">中文 (Китайский)</option>
                <option value="en">English (EN)</option>
                <option value="all">Mix (RU + 中文 + EN)</option>
              </select>
            </div>
            <div>
              <label for="newsInt">Интервал автопоказа новостей (мин)</label>
              <input type="number" id="newsInt" min="1" max="180" value="15" oninput="markDirty()">
            </div>
            <div>
              <label for="newsInc">Показывать темы (через запятую)</label>
              <input id="newsInc" placeholder="ЦБ, ставка, нефть, BTC, NVDA" oninput="markDirty()">
            </div>
            <div>
              <label for="newsExc">Стоп-слова (исключить)</label>
              <input id="newsExc" placeholder="спорт, шоу, кино" oninput="markDirty()">
            </div>
          </div>
          <div class="chip-row">
            <span class="sub" style="align-self:center">Пресеты фильтров:</span>
            <span class="chip" onclick="applyNewsPreset('ЦБ, ставка, инфляция, ВВП, рубль', '')">Макро</span>
            <span class="chip" onclick="applyNewsPreset('биржа, акции, нефть, золото, BTC, S&P', '')">Рынки</span>
            <span class="chip" onclick="applyNewsPreset('AI, ИИ, NVDA, Apple, чипы, OpenAI', '')">Tech &amp; AI</span>
            <span class="chip" onclick="applyNewsPreset('', 'политика, выборы, спорт, шоу')">Без политики</span>
            <span class="chip" onclick="applyNewsPreset('', '')">Сбросить</span>
          </div>

          <!-- МЕНЕДЖЕР ИСТОЧНИКОВ RSS / ATOM -->
          <div style="margin-top:14px;padding-top:12px;border-top:1px solid var(--border)">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <label style="margin:0;color:var(--text);font-weight:700">Активные RSS / Atom источники</label>
              <span class="sub" id="feedsCountNote">—</span>
            </div>
            <div class="feed-list" id="builtinFeedsList"></div>
            <div class="feed-list" id="customFeedsList"></div>

            <label style="margin-top:12px">Добавить свой RSS / Atom источник</label>
            <div class="add-feed-grid">
              <input id="newFeedName" placeholder="Название (РБК)">
              <input id="newFeedUrl" placeholder="https://example.com/rss.xml">
              <select id="newFeedLang">
                <option value="ru">RU</option>
                <option value="en">EN</option>
                <option value="zh">ZH</option>
              </select>
              <button class="sm" onclick="testNewFeedUrl()">🔍 Тест</button>
              <button class="sm primary" onclick="addCustomFeed()">➕ Добавить</button>
            </div>
            <div class="chip-row" id="feedSuggestionsRow"></div>
          </div>

          <div class="test-out" id="test-news"></div>
        </section>
      </div>

      <!-- 4. ТАМАГОЧИ (PET LAB) -->
      <div class="pane" id="pane-pet">
        <section class="card">
          <h2>
            <span id="petTitle">МОЭКСИК • LV 1</span>
            <span class="ver-tag" id="petMood">—</span>
          </h2>
          <div class="form-grid">
            <div>
              <div class="stat">
                <div class="stat-top"><span>Сытость</span><span id="pHunger">0%</span></div>
                <div class="bar"><span id="bHunger" style="background:var(--amber);width:0%"></span></div>
              </div>
              <div class="stat">
                <div class="stat-top"><span>Настроение</span><span id="pHappy">0%</span></div>
                <div class="bar"><span id="bHappy" style="background:var(--pink);width:0%"></span></div>
              </div>
            </div>
            <div>
              <div class="stat">
                <div class="stat-top"><span>Энергия</span><span id="pEnergy">0%</span></div>
                <div class="bar"><span id="bEnergy" style="background:var(--accent);width:0%"></span></div>
              </div>
              <div class="stat">
                <div class="stat-top"><span>Опыт (XP)</span><span id="pXp">0 / 100</span></div>
                <div class="bar"><span id="bXp" style="background:var(--green);width:0%"></span></div>
              </div>
            </div>
          </div>

          <div class="wardrobe">
            <div class="slot-item" id="perkGlasses"><div class="ico">🕶️</div><div class="nm">Очки трейдера</div><div class="lv">Уровень 2</div></div>
            <div class="slot-item" id="perkChain"><div class="ico">⛓️</div><div class="nm">Золотая цепь</div><div class="lv">Уровень 3</div></div>
            <div class="slot-item" id="perkCrown"><div class="ico">👑</div><div class="nm">Корона рынка</div><div class="lv">Уровень 5</div></div>
          </div>

          <div class="instant-strip" style="margin-bottom:12px">
            <button class="amber" onclick="petAction('feed')">☕ Покормить</button>
            <button class="green" onclick="petAction('play')">🕯 Поиграть</button>
            <button class="pink" onclick="petAction('pet')">❤️ Погладить</button>
            <button id="sleepBtn" onclick="petAction('sleep')">💤 Спать</button>
          </div>

          <div class="form-grid">
            <div>
              <label for="petChar">Персонаж (авто-реакция на рынок)</label>
              <select id="petChar" onchange="updatePetStyle()">
                <option value="auto">Авто (Бык на + / Медведь на −)</option>
                <option value="bull">Всегда Бык</option>
                <option value="bear">Всегда Медведь</option>
              </select>
            </div>
            <div>
              <label for="petSpd">Скорость анимации</label>
              <select id="petSpd" onchange="updatePetStyle()">
                <option value="fast">Быстро</option>
                <option value="normal">Средне</option>
                <option value="slow">Медленно</option>
              </select>
            </div>
          </div>
        </section>

        <section class="card">
          <h2><span>📜 Журнал событий питомца</span><span class="sub">Реакции и уход</span></h2>
          <div class="logs" id="petLogs" style="max-height:140px">Пока нет событий — покормите или погладьте питомца!</div>
        </section>
      </div>

      <!-- 5. УСТРОЙСТВО И ЛОГ -->
      <div class="pane" id="pane-device">
        <section class="card">
          <h2><span>📡 Телеметрия ESP8266 и подключение</span><span class="sub" id="transportLabel">—</span></h2>
          <div class="tele-grid">
            <div class="tele-box"><div class="k">RAM Free Heap</div><div class="v" id="sysHeap">—</div></div>
            <div class="tele-box"><div class="k">LittleFS Free</div><div class="v" id="sysFlash">—</div></div>
            <div class="tele-box"><div class="k">Wi-Fi RSSI</div><div class="v" id="sysRssi">—</div></div>
            <div class="tele-box"><div class="k">Кадров в RAM</div><div class="v" id="sysFrames">0</div></div>
          </div>
          <div class="form-grid">
            <div>
              <label for="deviceUrl">IP-адрес кубика SmallTV</label>
              <input id="deviceUrl" placeholder="http://192.168.0.126" oninput="markDirty()">
            </div>
            <div>
              <label for="firmwareType">Прошивка устройства</label>
              <select id="firmwareType" onchange="markDirty()">
                <option value="open">GeekMagic Open Firmware (TCP Turbo + RGB565)</option>
                <option value="stock">Stock Ultra-V9.0.54</option>
              </select>
            </div>
            <div>
              <label for="apiToken">Bearer API-токен</label>
              <input id="apiToken" placeholder="your_secure_token_here" oninput="markDirty()">
            </div>
            <div style="display:flex;align-items:flex-end">
              <button style="width:100%" onclick="trigger('cleanup_flash')">🧹 Очистить старые GIF из флеша</button>
            </div>
          </div>
        </section>

        <section class="card">
          <h2><span>🖥 Фильтруемый журнал</span><span class="sub" id="lastUpdate">—</span></h2>
          <div class="log-controls">
            <button class="sm active" data-lvl="ALL" onclick="setLogLevel('ALL')">ALL</button>
            <button class="sm" data-lvl="INFO" onclick="setLogLevel('INFO')">INFO</button>
            <button class="sm" data-lvl="WARNING" onclick="setLogLevel('WARNING')">WARN</button>
            <button class="sm" data-lvl="ERROR" onclick="setLogLevel('ERROR')">ERR</button>
            <input id="logSearch" placeholder="Поиск по логу…" oninput="renderLogs()">
            <button class="sm" onclick="copyLogs()">📋 Копировать</button>
            <button class="sm" onclick="downloadLogs()">⬇ .log</button>
          </div>
          <div class="logs" id="logs"></div>
        </section>
      </div>
    </main>
  </div>
</div>

<!-- ПЛАВАЮЩАЯ ПАНЕЛЬ НЕСОХРАНЁННЫХ ИЗМЕНЕНИЙ -->
<div class="unsaved-bar" id="unsavedBar">
  <span style="font-size:12.5px;font-weight:600;color:#fde68a">● Есть несохранённые изменения</span>
  <button class="dirty-glow sm" onclick="saveSettings()">Сохранить</button>
  <button class="sm" onclick="discardChanges()">Сбросить</button>
</div>

<!-- ВЫДВИЖНАЯ ШТОРКА ОТПРАВКИ СООБЩЕНИЯ С ЖИВЫМ ПРЕВЬЮ -->
<div class="drawer-backdrop" id="msgDrawer" onclick="if(event.target===this)closeMsgDrawer()">
  <div class="drawer">
    <div style="display:flex;justify-content:space-between;align-items:center">
      <h2 style="margin:0;font-size:15px">💬 Сообщение на кубик</h2>
      <button class="sm" onclick="closeMsgDrawer()">✕</button>
    </div>
    <div class="drawer-preview"><img id="alertPreviewImg" src="/api/preview" alt="Banner Preview"></div>
    <div class="chk-row" style="margin:0">
      <input type="checkbox" id="alertOverlayChk" checked onchange="refreshAlertPreview()">
      <label for="alertOverlayChk" style="margin:0;color:var(--text)">Поверх текущего кадра (Toast Overlay)</label>
    </div>
    <div>
      <label for="alertTitle">Заголовок</label>
      <input id="alertTitle" placeholder="Перерыв / Встреча!" oninput="scheduleAlertPreview()">
    </div>
    <div>
      <label for="alertColor">Цвет акцента</label>
      <select id="alertColor" onchange="refreshAlertPreview()">
        <option value="blue">Синий (Info)</option>
        <option value="green">Зелёный (OK)</option>
        <option value="amber">Янтарный (Внимание)</option>
        <option value="red">Красный (Срочно)</option>
      </select>
    </div>
    <div>
      <label for="alertBody">Текст сообщения</label>
      <textarea id="alertBody" placeholder="Появится мгновенно на 30 с без записи во флеш…" oninput="scheduleAlertPreview()"></textarea>
    </div>
    <button class="primary" style="padding:10px" onclick="sendAlert()">🚀 Отправить на экран кубика</button>
  </div>
</div>

<div class="toast" id="toast"></div>

<script>
const SLIDE_META = {
  weather: { title: '⛏ Погода MC', sub: '6 биомов' },
  radar:   { title: '🌬 Радар Windy', sub: 'Карта + ветер' },
  chart:   { title: '📈 График', sub: 'Тикер' },
  board:   { title: '📊 Сводка 2×2', sub: '4 индекса' },
  pet:     { title: '🐂 Тамагочи', sub: 'Бык / Медведь' },
  news:    { title: '📰 Новости', sub: 'Лента RSS' }
};

let uiLang = 'ru';
let lastPreviewVersion = -1;
let settingsHydrated = false;
let isDirty = false;
let lastStatus = null;
let rawLogs = [];
let logLevel = 'ALL';
let carouselOrder = ['weather', 'radar', 'chart', 'board', 'pet', 'news'];
let carouselDisabled = new Set();
let builtinNewsFeeds = [];
let newsFeedSuggestions = [];
let newsDisabledFeeds = new Set();
let newsCustomFeeds = [];
let dragSrcKind = null;
let alertPreviewTimer = null;

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(window._tt);
  window._tt = setTimeout(() => el.classList.remove('show'), 2200);
}

async function postJson(url, body) {
  const res = await fetch(url, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body || {})
  });
  return res.json();
}

function markDirty() {
  isDirty = true;
  document.getElementById('unsavedBar').classList.add('show');
}

function clearDirty() {
  isDirty = false;
  document.getElementById('unsavedBar').classList.remove('show');
}

function discardChanges() {
  clearDirty();
  settingsHydrated = false;
  refresh();
  toast('Изменения отменены');
}

function switchTab(name) {
  if (isDirty && !confirm('Есть несохранённые изменения. Перейти на другую вкладку? (Они останутся в форме до сохранения)')) {
    return;
  }
  document.querySelectorAll('#mainTabs button').forEach(b => b.classList.toggle('active', b.dataset.tab === name));
  document.querySelectorAll('.pane').forEach(p => p.classList.toggle('active', p.id === 'pane-' + name));
  if (name === 'screens') renderCarouselGrid();
}

function setUiLang(lang) {
  uiLang = lang;
  document.querySelectorAll('#langSwitch button').forEach(b => b.classList.toggle('active', b.dataset.lang === lang));
  postJson('/api/settings', {ui_lang: lang}).then(() => { toast('Язык обновлён'); refresh(); });
}

function toggleInspector() {
  const layer = document.getElementById('inspectorLayer');
  const on = layer.classList.toggle('on');
  document.getElementById('inspectorBtn').classList.toggle('active', on);
}

function downloadSnapshot() {
  window.location.href = '/api/snapshot';
}

function forceRefreshActive() {
  if (!lastStatus) return;
  const k = lastStatus.active_kind;
  const map = {weather:'show_weather', radar:'show_radar', chart:'show_chart', board:'show_board', pet:'show_pet', news:'show_news'};
  trigger(map[k] || 'show_weather');
}

async function togglePauseAir() {
  if (!lastStatus) return;
  const isPaused = lastStatus.settings.mode === 'pause';
  const target = isPaused ? (window._prevMode || 'weather') : 'pause';
  if (!isPaused) window._prevMode = lastStatus.settings.mode;
  await setMode(target);
}

async function setMode(mode) {
  await postJson('/api/settings', {mode});
  toast('Режим переключён');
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
  await postJson('/api/settings', {
    pet_character: document.getElementById('petChar').value,
    pet_speed: document.getElementById('petSpd').value
  });
  toast('Стиль питомца обновлён');
}

async function applyBrightness() {
  const brightness = parseInt(document.getElementById('brtRange').value, 10);
  await postJson('/api/brightness', {brightness});
  toast(`Яркость: ${brightness}%`);
}

async function setBrtPreset(preset) {
  if (preset === 'auto') {
    const cur = !document.getElementById('nightMode').checked;
    document.getElementById('nightMode').checked = cur;
    await postJson('/api/settings', {night_mode: cur});
    toast(cur ? 'Авто-яркость включена' : 'Авто-яркость выключена');
  } else if (preset === 'day') {
    const v = parseInt(document.getElementById('dayBrt').value || '85', 10);
    document.getElementById('brtRange').value = v;
    document.getElementById('brtVal').textContent = v + '%';
    await postJson('/api/brightness', {brightness: v, night_mode: false});
    toast(`Дневная яркость (${v}%)`);
  } else if (preset === 'night') {
    const v = parseInt(document.getElementById('nightBrt').value || '18', 10);
    document.getElementById('brtRange').value = v;
    document.getElementById('brtVal').textContent = v + '%';
    await postJson('/api/brightness', {brightness: v});
    toast(`Ночная яркость (${v}%)`);
  }
  refresh();
}

async function toggleAutostart() {
  await postJson('/api/settings', {autostart: document.getElementById('autostartChk').checked});
  toast('Автозапуск обновлён');
}

function applyNewsPreset(inc, exc) {
  document.getElementById('newsInc').value = inc;
  document.getElementById('newsExc').value = exc;
  markDirty();
  toast('Пресет фильтров применён (нажмите Сохранить)');
}

async function testSource(src) {
  const box = document.getElementById('test-' + src);
  box.className = 'test-out show';
  box.textContent = 'Проверка источника…';
  const r = await postJson('/api/test_source', {source: src});
  box.className = 'test-out show ' + (r.ok ? 'ok' : 'err');
  box.textContent = `${r.ok ? '✓ OK' : '✕ ERR'} (${r.ms} мс) — ${r.detail}`;
}

function renderNewsFeeds() {
  const selLang = document.getElementById('newsLang').value || 'ru';
  const bBox = document.getElementById('builtinFeedsList');
  const cBox = document.getElementById('customFeedsList');
  const sRow = document.getElementById('feedSuggestionsRow');
  if (!bBox || !cBox) return;

  let activeCount = 0;
  bBox.innerHTML = '';
  builtinNewsFeeds.forEach(f => {
    if (selLang !== 'all' && f.lang !== selLang) return;
    const on = !newsDisabledFeeds.has(f.id);
    if (on) activeCount++;
    const row = document.createElement('div');
    row.className = 'feed-row' + (on ? '' : ' dim');
    row.innerHTML = `
      <input type="checkbox" ${on ? 'checked' : ''} onchange="toggleBuiltinFeed('${f.id.replace(/'/g,"\\'")}', this.checked)">
      <span class="feed-badge">${f.lang}</span>
      <div class="feed-meta">
        <div class="feed-name">${f.name}</div>
        <div class="feed-url">${f.url}</div>
      </div>
      <span class="sub">встроен</span>
    `;
    bBox.appendChild(row);
  });

  cBox.innerHTML = '';
  newsCustomFeeds.forEach((f, idx) => {
    const matchLang = (selLang === 'all' || f.lang === selLang);
    const on = f.enabled !== false;
    if (on && matchLang) activeCount++;
    const row = document.createElement('div');
    row.className = 'feed-row' + (on && matchLang ? '' : ' dim');
    row.innerHTML = `
      <input type="checkbox" ${on ? 'checked' : ''} onchange="toggleCustomFeed(${idx}, this.checked)">
      <span class="feed-badge">${f.lang}</span>
      <div class="feed-meta">
        <div class="feed-name">${(f.name||'RSS').replace(/</g,'&lt;')}</div>
        <div class="feed-url">${(f.url||'').replace(/</g,'&lt;')}</div>
      </div>
      <button class="sm" title="Проверить ленту" onclick="testCustomFeedIdx(${idx})">🔍</button>
      <button class="sm danger" title="Удалить" onclick="removeCustomFeed(${idx})">🗑</button>
    `;
    cBox.appendChild(row);
  });

  document.getElementById('feedsCountNote').textContent = `Активно для «${selLang.toUpperCase()}»: ${activeCount}`;

  if (sRow && newsFeedSuggestions.length) {
    sRow.innerHTML = '<span class="sub" style="align-self:center">Быстро добавить:</span>' +
      newsFeedSuggestions.map((s, i) => `<span class="chip" onclick="addSuggestedFeed(${i})">+ ${s.name} (${s.lang.toUpperCase()})</span>`).join('');
  }
}

function toggleBuiltinFeed(id, enabled) {
  if (enabled) newsDisabledFeeds.delete(id); else newsDisabledFeeds.add(id);
  markDirty();
  renderNewsFeeds();
}

function toggleCustomFeed(idx, enabled) {
  if (newsCustomFeeds[idx]) {
    newsCustomFeeds[idx].enabled = enabled;
    markDirty();
    renderNewsFeeds();
  }
}

function removeCustomFeed(idx) {
  newsCustomFeeds.splice(idx, 1);
  markDirty();
  renderNewsFeeds();
}

function addCustomFeed() {
  const name = document.getElementById('newFeedName').value.trim();
  const url = document.getElementById('newFeedUrl').value.trim();
  const lang = document.getElementById('newFeedLang').value;
  if (!url.startsWith('http://') && !url.startsWith('https://')) {
    toast('Укажите корректный URL (https://...)');
    return;
  }
  newsCustomFeeds.push({name: name || 'My RSS', url, lang, enabled: true});
  document.getElementById('newFeedName').value = '';
  document.getElementById('newFeedUrl').value = '';
  markDirty();
  renderNewsFeeds();
  toast('Источник добавлен (нажмите Сохранить)');
}

function addSuggestedFeed(idx) {
  const s = newsFeedSuggestions[idx];
  if (!s) return;
  if (newsCustomFeeds.some(f => f.url === s.url)) {
    toast(`${s.name} уже добавлен`);
    return;
  }
  newsCustomFeeds.push({name: s.name, url: s.url, lang: s.lang, enabled: true});
  markDirty();
  renderNewsFeeds();
  toast(`Добавлен ${s.name} (нажмите Сохранить)`);
}

async function testFeedDirect(name, url, lang) {
  const box = document.getElementById('test-news');
  box.className = 'test-out show';
  box.textContent = `Проверяю ${name || url}…`;
  const r = await postJson('/api/test_feed', {name, url, lang});
  box.className = 'test-out show ' + (r.ok ? 'ok' : 'err');
  box.textContent = `${r.ok ? '✓ OK' : '✕ ERR'} (${r.ms} мс) — ${r.detail}`;
}

function testNewFeedUrl() {
  const url = document.getElementById('newFeedUrl').value.trim();
  if (!url.startsWith('http')) { toast('Введите URL RSS-ленты'); return; }
  testFeedDirect(document.getElementById('newFeedName').value.trim() || 'RSS', url, document.getElementById('newFeedLang').value);
}

function testCustomFeedIdx(idx) {
  const f = newsCustomFeeds[idx];
  if (f) testFeedDirect(f.name, f.url, f.lang);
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
    carousel_order: carouselOrder,
    carousel_disabled: Array.from(carouselDisabled),
    night_start_hour: parseInt(document.getElementById('nightStart').value, 10),
    night_end_hour: parseInt(document.getElementById('nightEnd').value, 10),
    day_brightness: parseInt(document.getElementById('dayBrt').value, 10),
    night_brightness: parseInt(document.getElementById('nightBrt').value, 10),
    night_mode: document.getElementById('nightMode').checked,
    alert_threshold_pct: parseFloat(document.getElementById('alertThr').value),
    alert_enabled: document.getElementById('alertEnabled').checked,
    news_include: document.getElementById('newsInc').value,
    news_exclude: document.getElementById('newsExc').value,
    news_disabled_feeds: Array.from(newsDisabledFeeds),
    news_custom_feeds: newsCustomFeeds,
  };
  await postJson('/api/settings', payload);
  clearDirty();
  toast('Настройки сохранены');
  setTimeout(refresh, 200);
}

/* ---------- SCREEN STUDIO: DRAG-AND-DROP CAROUSEL ---------- */
function renderCarouselGrid() {
  const grid = document.getElementById('carouselGrid');
  if (!grid) return;
  const v = lastPreviewVersion;
  grid.innerHTML = '';
  carouselOrder.forEach((kind, idx) => {
    const meta = SLIDE_META[kind] || {title: kind, sub: ''};
    const isOff = carouselDisabled.has(kind);
    const card = document.createElement('div');
    card.className = 'slide-card' + (isOff ? ' off' : '');
    card.draggable = true;
    card.dataset.kind = kind;
    card.ondragstart = () => { dragSrcKind = kind; card.classList.add('dragging'); };
    card.ondragend = () => { card.classList.remove('dragging'); };
    card.ondragover = (e) => { e.preventDefault(); };
    card.ondrop = (e) => {
      e.preventDefault();
      if (!dragSrcKind || dragSrcKind === kind) return;
      const from = carouselOrder.indexOf(dragSrcKind);
      const to = carouselOrder.indexOf(kind);
      if (from < 0 || to < 0) return;
      carouselOrder.splice(from, 1);
      carouselOrder.splice(to, 0, dragSrcKind);
      markDirty();
      renderCarouselGrid();
    };
    card.innerHTML = `
      <div class="slide-head">
        <span>${idx + 1}. ${meta.title}</span>
        <input type="checkbox" style="width:auto" ${isOff ? '' : 'checked'} onchange="toggleSlide('${kind}', this.checked)">
      </div>
      <div class="slide-thumb"><img src="/api/preview/${kind}?v=${v}" alt="${kind}"></div>
      <div class="slide-actions">
        <button onclick="moveSlide('${kind}', -1)">◀</button>
        <button onclick="moveSlide('${kind}', 1)">▶</button>
        <button class="primary" style="flex:1" onclick="trigger('show_${kind}')">Показать</button>
      </div>
    `;
    grid.appendChild(card);
  });
}

function toggleSlide(kind, enabled) {
  if (enabled) carouselDisabled.delete(kind); else carouselDisabled.add(kind);
  markDirty();
  renderCarouselGrid();
}

function moveSlide(kind, dir) {
  const i = carouselOrder.indexOf(kind);
  const j = i + dir;
  if (i < 0 || j < 0 || j >= carouselOrder.length) return;
  [carouselOrder[i], carouselOrder[j]] = [carouselOrder[j], carouselOrder[i]];
  markDirty();
  renderCarouselGrid();
}

/* ---------- SLIDE-OVER MESSAGE DRAWER ---------- */
function openMsgDrawer() {
  document.getElementById('msgDrawer').classList.add('open');
  refreshAlertPreview();
}
function closeMsgDrawer() {
  document.getElementById('msgDrawer').classList.remove('open');
}
function scheduleAlertPreview() {
  clearTimeout(alertPreviewTimer);
  alertPreviewTimer = setTimeout(refreshAlertPreview, 250);
}
async function refreshAlertPreview() {
  try {
    const res = await fetch('/api/alert_preview', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        title: document.getElementById('alertTitle').value.trim(),
        body: document.getElementById('alertBody').value.trim(),
        color: document.getElementById('alertColor').value,
        overlay: document.getElementById('alertOverlayChk').checked
      })
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const img = document.getElementById('alertPreviewImg');
    if (img._objUrl) URL.revokeObjectURL(img._objUrl);
    img._objUrl = url;
    img.src = url;
  } catch (e) {}
}
async function sendAlert() {
  const title = document.getElementById('alertTitle').value.trim();
  const body = document.getElementById('alertBody').value.trim();
  const color = document.getElementById('alertColor').value;
  const overlay = document.getElementById('alertOverlayChk').checked;
  if (!title && !body) { toast('Введите заголовок или текст'); return; }
  const r = await postJson('/api/alert', {title, body, color, overlay});
  toast(r.message || 'Отправлено на кубик');
  closeMsgDrawer();
  setTimeout(refresh, 250);
}

/* ---------- LOGS FILTERING & EXPORT ---------- */
function setLogLevel(lvl) {
  logLevel = lvl;
  document.querySelectorAll('.log-controls [data-lvl]').forEach(b => b.classList.toggle('active', b.dataset.lvl === lvl));
  renderLogs();
}
function renderLogs() {
  const q = (document.getElementById('logSearch').value || '').toLowerCase();
  const filtered = rawLogs.filter(line => {
    if (logLevel !== 'ALL' && !line.includes('[' + logLevel + ']')) return false;
    if (q && !line.toLowerCase().includes(q)) return false;
    return true;
  });
  document.getElementById('logs').innerHTML = filtered.map(line => {
    const esc = line.replace(/&/g,'&amp;').replace(/</g,'&lt;');
    const cls = line.includes('[ERROR]') ? 'log-err' : (line.includes('[WARNING]') ? 'log-warn' : 'log-info');
    return `<div class="${cls}">${esc}</div>`;
  }).join('');
}
function copyLogs() {
  navigator.clipboard?.writeText(rawLogs.join('\n'));
  toast('Лог скопирован в буфер');
}
function downloadLogs() {
  const blob = new Blob([rawLogs.join('\n')], {type: 'text/plain;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'smalltv-studio.log';
  a.click();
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
    lastStatus = s;

    if (!settingsHydrated) {
      uiLang = s.settings.ui_lang || 'ru';
      document.querySelectorAll('#langSwitch button').forEach(b => b.classList.toggle('active', b.dataset.lang === uiLang));
      hydrateSelect(s.presets, s.settings.ticker);
      document.getElementById('tickerSel').value = s.settings.ticker;
      document.getElementById('boardPreset').value = s.settings.board_preset || 'moex';
      document.getElementById('newsLang').value = s.settings.news_lang || 'ru';
      document.getElementById('newsInt').value = s.settings.news_interval_min;
      document.getElementById('newsDur').value = s.settings.news_display_sec;
      document.getElementById('carouselStep').value = s.settings.carousel_step_min || 4;
      document.getElementById('nightStart').value = s.settings.night_start_hour ?? 0;
      document.getElementById('nightEnd').value = s.settings.night_end_hour ?? 8;
      document.getElementById('dayBrt').value = s.settings.day_brightness ?? 80;
      document.getElementById('nightBrt').value = s.settings.night_brightness ?? 18;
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
      if (Array.isArray(s.settings.carousel_order)) carouselOrder = [...s.settings.carousel_order];
      carouselDisabled = new Set(s.settings.carousel_disabled || []);
      builtinNewsFeeds = s.builtin_news_feeds || [];
      newsFeedSuggestions = s.news_feed_suggestions || [];
      newsDisabledFeeds = new Set(s.settings.news_disabled_feeds || []);
      newsCustomFeeds = (s.settings.news_custom_feeds || []).map(x => ({...x}));
      renderNewsFeeds();
      settingsHydrated = true;
    }

    const sp = s.space || {};
    const upM = sp.uptime_sec != null ? `${Math.floor(sp.uptime_sec / 3600)}h ${Math.floor((sp.uptime_sec % 3600) / 60)}m` : '—';
    const hostShort = (s.device_url || '').replace(/^https?:\/\//, '');
    document.getElementById('headerTele').textContent = `${hostShort} · ${upM} · 0 Flash Writes`;

    const devDot = document.getElementById('devDot');
    devDot.className = 'dot ' + (s.online ? 'ok' : 'err');
    document.getElementById('devStatus').textContent = s.online ? 'Онлайн' : 'Офлайн';
    document.getElementById('statusPill').title =
      `Транспорт: ${s.transport} | RSSI: ${sp.rssi ?? '—'} dBm | Heap: ${sp.free_heap ? (sp.free_heap/1024).toFixed(1)+' KB' : '—'}`;

    const airBtn = document.getElementById('airToggleBtn');
    const paused = s.settings.mode === 'pause';
    airBtn.textContent = paused ? '▶ В эфир' : '⏸ Пауза';
    airBtn.className = paused ? 'green' : '';

    document.getElementById('brtAutoBtn').classList.toggle('active', !!s.settings.night_mode);
    document.getElementById('inspectorInfo').textContent =
      `240×240 RGB565 · ${s.transport} · ${s.active_kind} · #${s.frames_streamed}`;

    document.getElementById('tlKind').textContent = `Эфир: ${s.preview_label || '—'}`;
    const rem = s.timeline_rem_sec || 0;
    document.getElementById('tlCountdown').textContent = rem > 0 ? `${Math.floor(rem/60)}:${String(rem%60).padStart(2,'0')}` : 'LIVE';
    document.getElementById('tlProgress').style.width = (rem > 0 ? s.timeline_pct : 100) + '%';

    document.getElementById('sysHeap').textContent = sp.free_heap != null ? `${(sp.free_heap / 1024).toFixed(1)} KB` : '—';
    document.getElementById('sysFlash').textContent = sp.free != null ? `${Math.round(sp.free / 1024)} KB` : '—';
    document.getElementById('sysRssi').textContent = sp.rssi != null ? `${sp.rssi} dBm` : '—';
    document.getElementById('sysFrames').textContent = String(s.frames_streamed || 0);
    document.getElementById('transportLabel').textContent = s.transport === 'tcp_turbo' ? '⚡ TCP Turbo (:8765)' : s.transport;

    const mkt = s.market || s.imoex;
    const mp = document.getElementById('moexPill');
    if (mkt && mkt.last != null) {
      const sg = mkt.pct >= 0 ? '+' : '';
      mp.textContent = `${mkt.title || s.settings.ticker_title}: ${mkt.last.toFixed(1)} (${sg}${mkt.pct.toFixed(2)}%)`;
      mp.style.color = mkt.pct >= 0 ? '#4ade80' : '#f87171';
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
    document.getElementById('sleepBtn').textContent = p.sleeping ? '☀ Разбудить' : '💤 Спать';

    const acc = new Set(p.accessories || []);
    document.getElementById('perkGlasses').classList.toggle('unlocked', acc.has('glasses'));
    document.getElementById('perkChain').classList.toggle('unlocked', acc.has('chain'));
    document.getElementById('perkCrown').classList.toggle('unlocked', acc.has('crown'));

    if (s.pet_logs && s.pet_logs.length) {
      document.getElementById('petLogs').innerHTML = s.pet_logs
        .map(l => `<div>${l.replace(/&/g,'&amp;').replace(/</g,'&lt;')}</div>`).join('');
    }

    document.getElementById('previewLabel').textContent = s.preview_label || '—';
    if (s.preview_version !== lastPreviewVersion) {
      lastPreviewVersion = s.preview_version;
      document.getElementById('previewImg').src = '/api/preview?v=' + s.preview_version;
      if (document.getElementById('pane-screens').classList.contains('active')) {
        renderCarouselGrid();
      }
    }

    rawLogs = s.logs || [];
    renderLogs();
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

        def _send_binary(self, raw: bytes, mime: str, filename: str | None = None) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if filename:
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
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
                self._send_binary(raw, mime)
                return

            if path.startswith("/api/preview/"):
                kind = path.split("/api/preview/", 1)[1].strip("/")
                raw, mime = controller.get_preview_by_kind(kind)
                self._send_binary(raw, mime)
                return

            if path == "/api/snapshot":
                raw, mime = controller.get_preview()
                ext = "gif" if mime == "image/gif" else "jpg"
                self._send_binary(raw, mime, filename=f"smalltv-snapshot.{ext}")
                return

            self._send_json({"error": "Not found"}, status=404)

        def do_POST(self) -> None:
            path = urlparse(self.path).path
            data = self._read_json()

            if path == "/api/window/show":
                self._send_json({"ok": controller.request_show_window()})
                return

            if path == "/api/settings":
                updated = controller.update_settings(data)
                self._send_json({"ok": True, "settings": updated})
                return

            if path == "/api/action":
                msg = controller.enqueue_action(str(data.get("action", "")))
                self._send_json({"ok": True, "message": msg})
                return

            if path == "/api/test_source":
                res = controller.test_source(str(data.get("source", "")))
                self._send_json(res)
                return

            if path == "/api/test_feed":
                res = controller.test_custom_feed(
                    str(data.get("name", "RSS"))[:32],
                    str(data.get("url", ""))[:400],
                    str(data.get("lang", "ru")),
                )
                self._send_json(res)
                return

            if path == "/api/pet":
                snap = controller.pet_interact(str(data.get("action", "")))
                self._send_json({"ok": True, "pet": snap, "message": snap.get("mood_label", "OK")})
                return

            if path == "/api/brightness":
                ok = controller.apply_brightness(
                    int(data.get("brightness", 80)),
                    night_mode=data.get("night_mode"),
                )
                self._send_json({"ok": ok})
                return

            if path == "/api/alert_preview":
                title = str(data.get("title", ""))[:60]
                body = str(data.get("body", ""))[:180]
                color = str(data.get("color", "blue"))
                overlay = bool(data.get("overlay", True))
                raw = controller.render_alert_preview_bytes(title, body, color, overlay=overlay)
                self._send_binary(raw, "image/jpeg")
                return

            if path == "/api/alert":
                title = str(data.get("title", ""))[:60]
                body = str(data.get("body", ""))[:180]
                color = str(data.get("color", "blue"))
                overlay = bool(data.get("overlay", False))
                msg = controller.enqueue_alert(title, body, color, overlay=overlay)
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
    logger.info("SmallTV-Ultra Studio v3.0 запущен: http://%s:%d", host, actual_port)
    return server
