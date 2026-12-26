"""Отрисовка новостей (анимированный GIF с появлением на фоне) и графика MOEX (240x240)."""

from __future__ import annotations

import io
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

import config
from i18n import tr, tr_mood, tr_timeframe
from moex import MoexChartData
from news import NewsItem

SIZE = 240

BOLD_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\tahomabd.ttf",
    r"C:\Windows\Fonts\calibrib.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]

REGULAR_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\segoeui.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\tahoma.ttf",
    r"C:\Windows\Fonts\calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


CJK_BOLD_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simsun.ttc",
]

CJK_REGULAR_FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",
    r"C:\Windows\Fonts\simsun.ttc",
    r"C:\Windows\Fonts\simhei.ttf",
]


def _has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" or "\u3000" <= ch <= "\u303f" for ch in (text or ""))


def _load_font(
    size: int,
    bold: bool = False,
    cjk: bool = False,
) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    if cjk:
        candidates = (CJK_BOLD_FONT_CANDIDATES if bold else CJK_REGULAR_FONT_CANDIDATES) + (
            BOLD_FONT_CANDIDATES if bold else REGULAR_FONT_CANDIDATES
        )
    else:
        candidates = BOLD_FONT_CANDIDATES if bold else REGULAR_FONT_CANDIDATES
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _alpha_layer(base: Image.Image, draw_fn) -> Image.Image:
    """Рисует на отдельном прозрачном слое и честно композитит через alpha_composite."""
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw_fn(ImageDraw.Draw(layer))
    return Image.alpha_composite(base, layer)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
    max_lines: int,
) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []

    # Посимвольный перенос для китайского / CJK (где нет пробелов между словами)
    if _has_cjk(text):
        lines: list[str] = []
        current = ""
        for idx, ch in enumerate(text):
            candidate = current + ch
            if draw.textbbox((0, 0), candidate, font=font)[2] <= max_width or not current:
                current = candidate
            else:
                lines.append(current)
                current = ch
                if len(lines) == max_lines - 1:
                    rest = text[idx:]
                    if draw.textbbox((0, 0), rest, font=font)[2] > max_width:
                        trimmed = rest
                        while trimmed and draw.textbbox((0, 0), trimmed + "…", font=font)[2] > max_width:
                            trimmed = trimmed[:-1].rstrip("，、；：—- ")
                        rest = (trimmed + "…") if trimmed else "…"
                    lines.append(rest)
                    return lines[:max_lines]
        if current:
            lines.append(current)
        return lines[:max_lines]

    words = text.split()
    if not words:
        return []

    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        candidate = f"{current} {word}"
        width = draw.textbbox((0, 0), candidate, font=font)[2]
        if width <= max_width:
            current = candidate
        else:
            lines.append(current)
            current = word
            if len(lines) == max_lines - 1:
                break

    used_words = sum(len(line.split()) for line in lines)
    rest_words = words[used_words:]
    if rest_words:
        rest = " ".join(rest_words)
        if draw.textbbox((0, 0), rest, font=font)[2] > max_width:
            while rest_words and draw.textbbox((0, 0), " ".join(rest_words) + "…", font=font)[2] > max_width:
                rest_words.pop()
            if rest_words:
                rest = " ".join(rest_words).rstrip(" ,;:-—.") + "…"
            else:
                trimmed = words[used_words]
                while trimmed and draw.textbbox((0, 0), trimmed + "…", font=font)[2] > max_width:
                    trimmed = trimmed[:-1].rstrip(" ,;:-—.")
                rest = (trimmed + "…") if trimmed else "…"
        lines.append(rest)
    return lines[:max_lines]


def _build_procedural_news_bg(seed_text: str) -> Image.Image:
    """Стильный финансовый фон, если у RSS-новости нет картинки."""
    h = sum(ord(ch) for ch in seed_text) % 3
    palettes = [
        ((10, 22, 42), (24, 72, 124), (56, 189, 248)),
        ((10, 26, 30), (16, 86, 80), (45, 212, 191)),
        ((24, 18, 44), (78, 46, 126), (167, 139, 250)),
    ]
    c_top, c_bot, accent = palettes[h]

    img = Image.new("RGBA", (SIZE, SIZE), (*c_top, 255))
    bg_draw = ImageDraw.Draw(img)
    for y in range(SIZE):
        t = y / (SIZE - 1)
        r = int(c_top[0] * (1 - t) + c_bot[0] * t)
        g = int(c_top[1] * (1 - t) + c_bot[1] * t)
        b = int(c_top[2] * (1 - t) + c_bot[2] * t)
        bg_draw.line((0, y, SIZE, y), fill=(r, g, b, 255))

    # Мягкие световые пятна
    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse((115, -60, 295, 120), fill=(*accent, 110))
    gdraw.ellipse((-75, 105, 105, 285), fill=(*accent, 55))
    glow = glow.filter(ImageFilter.GaussianBlur(30))
    img = Image.alpha_composite(img, glow)

    # Тонкая фоновая сетка
    def draw_grid(d: ImageDraw.ImageDraw) -> None:
        for step in range(24, SIZE, 36):
            d.line((0, step, SIZE, step), fill=(255, 255, 255, 18), width=1)
            d.line((step, 0, step, SIZE), fill=(255, 255, 255, 14), width=1)

    img = _alpha_layer(img, draw_grid)

    # Декоративные столбики и линия тренда
    def draw_motif(d: ImageDraw.ImageDraw) -> None:
        bars = [26, 40, 32, 54, 48, 68, 62, 84, 72, 92]
        for i, bh in enumerate(bars):
            x = 18 + i * 21
            y_top = 132 - bh
            d.rounded_rectangle((x, y_top, x + 10, 142), radius=3, fill=(*accent, 58))

        pts = [(10 + i * 24, 112 - int(math.sin(i * 0.7 + h) * 18) - i * 4) for i in range(10)]
        d.line(pts, fill=(*accent, 185), width=3, joint="curve")
        px, py = pts[-1]
        d.ellipse((px - 7, py - 7, px + 7, py + 7), fill=(*accent, 90))
        d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=(255, 255, 255, 235))

    img = _alpha_layer(img, draw_motif)
    return img.convert("RGB")


def _prepare_news_bg(item: NewsItem) -> Image.Image:
    if item.image_bytes:
        try:
            with Image.open(io.BytesIO(item.image_bytes)) as src:
                rgb = src.convert("RGB")
                fitted = ImageOps.fit(rgb, (SIZE, SIZE), method=Image.Resampling.LANCZOS)
                fitted = ImageEnhance.Color(fitted).enhance(1.08)
                fitted = ImageEnhance.Contrast(fitted).enhance(1.05)
                return fitted
        except Exception:
            pass
    return _build_procedural_news_bg(item.title)


def _build_news_overlay(item: NewsItem) -> Image.Image:
    """RGBA-слой (2× → LANCZOS) с контрастными тегами, тёмной подложкой и чётким текстом."""
    S = 2
    w, h = SIZE * S, SIZE * S
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    # Плавная виньетка сверху и плотное затемнение снизу, чтобы фон не мешал чтению
    for y in range(h):
        t = y / (h - 1)
        top_shade = 155 * max(0.0, 1.0 - t / 0.24) ** 1.4
        bot_shade = 238 * max(0.0, (t - 0.22) / 0.78) ** 1.05
        alpha = int(min(242, max(top_shade, bot_shade)))
        draw.line((0, y, w, y), fill=(6, 9, 17, alpha))

    lang = getattr(item, "lang", "ru")
    use_cjk = lang == "zh" or _has_cjk(item.title) or _has_cjk(item.source)

    font_badge = _load_font(11 * S, bold=True, cjk=use_cjk)
    font_time = _load_font(11 * S, bold=True)
    font_sent = _load_font(10 * S, bold=True, cjk=use_cjk)
    font_title = _load_font(15 * S if use_cjk else 16 * S, bold=True, cjk=use_cjk)
    font_body = _load_font(12 * S if use_cjk else 13 * S, bold=False, cjk=use_cjk)

    # Спокойные благородные акценты тональности (без кричащего неона)
    sent_labels = {
        "zh": {
            "positive": ("▲ 利好", (20, 83, 45), (110, 231, 183)),
            "negative": ("▼ 风险", (127, 29, 29), (252, 165, 165)),
            "neutral": ("● 中性", (30, 58, 108), (125, 211, 252)),
        },
        "en": {
            "positive": ("▲ POSITIVE", (20, 83, 45), (110, 231, 183)),
            "negative": ("▼ RISK", (127, 29, 29), (252, 165, 165)),
            "neutral": ("● NEUTRAL", (30, 58, 108), (125, 211, 252)),
        },
        "ru": {
            "positive": ("▲ ПОЗИТИВ", (20, 83, 45), (110, 231, 183)),
            "negative": ("▼ РИСК", (127, 29, 29), (252, 165, 165)),
            "neutral": ("● НЕЙТР", (30, 58, 108), (125, 211, 252)),
        },
    }
    lang_map = sent_labels.get(lang, sent_labels["ru"])
    s_label, s_bg, s_hi = lang_map.get(getattr(item, "sentiment", "neutral"), lang_map["neutral"])

    # Время публикации справа сверху (плотная тёмная плашка с тонкой рамкой)
    time_bbox = draw.textbbox((0, 0), item.published, font=font_time)
    time_w = time_bbox[2] - time_bbox[0]
    time_left = w - time_w - 22 * S

    def draw_top_pills(d: ImageDraw.ImageDraw) -> None:
        # Тень + плашка времени
        d.rounded_rectangle((time_left + S, 11 * S, w - 9 * S, 31 * S), radius=7 * S, fill=(0, 0, 0, 165))
        d.rounded_rectangle(
            (time_left, 10 * S, w - 10 * S, 30 * S),
            radius=7 * S,
            fill=(8, 12, 22, 238),
            outline=(255, 255, 255, 110),
            width=S,
        )
        d.text((time_left + 6 * S, 13 * S), item.published, font=font_time, fill=(255, 255, 255, 255))

        # Верхний бейдж источника (плотный контрастный цвет + тень + рамка)
        src_short = item.source.upper().split()[0]
        badge_text = src_short
        max_badge_w = time_left - 18 * S
        tb = d.textbbox((0, 0), badge_text, font=font_badge)
        bw = min(tb[2] - tb[0] + 18 * S, max_badge_w)

        d.rounded_rectangle((11 * S, 11 * S, 11 * S + bw, 31 * S), radius=7 * S, fill=(0, 0, 0, 175))
        d.rounded_rectangle(
            (10 * S, 10 * S, 10 * S + bw, 30 * S),
            radius=7 * S,
            fill=(15, 23, 42, 238),
            outline=(*s_hi, 175),
            width=S,
        )
        d.text((19 * S, 13 * S), badge_text, font=font_badge, fill=(241, 245, 249, 255))

    overlay = _alpha_layer(overlay, draw_top_pills)

    # Строгий лимит строк (3 строки заголовка + 2 строки лида) с предсказуемым многоточием
    probe = ImageDraw.Draw(overlay)
    title_lines = _wrap_text(probe, item.title, font_title, max_width=204 * S, max_lines=3)
    summary_lines = _wrap_text(probe, item.summary, font_body, max_width=204 * S, max_lines=2) if item.summary else []

    title_lh = 19 * S
    body_lh = 16 * S
    total_text_h = len(title_lines) * title_lh + (7 * S + len(summary_lines) * body_lh if summary_lines else 0)
    card_top = max(62 * S, h - 10 * S - total_text_h - 16 * S)

    def draw_text_card(d: ImageDraw.ImageDraw) -> None:
        # Плотная тёмная карточка под текстом — полностью изолирует буквы от пестроты фото
        d.rounded_rectangle(
            (8 * S, card_top, w - 8 * S, h - 8 * S),
            radius=12 * S,
            fill=(8, 12, 22, 226),
            outline=(*s_hi, 155),
            width=S,
        )

        # Яркий непрозрачный тег тональности на верхней кромке карточки (не сливается с фото)
        sw = d.textbbox((0, 0), s_label, font=font_sent)[2] + 16 * S
        tag_y0 = card_top - 10 * S
        tag_y1 = card_top + 9 * S
        d.rounded_rectangle((17 * S, tag_y0 + S, 17 * S + sw, tag_y1 + S), radius=6 * S, fill=(0, 0, 0, 185))
        d.rounded_rectangle(
            (16 * S, tag_y0, 16 * S + sw, tag_y1),
            radius=6 * S,
            fill=(*s_bg, 255),
            outline=(255, 255, 255, 170),
            width=S,
        )
        d.text((24 * S, tag_y0 + 3 * S), s_label, font=font_sent, fill=(255, 255, 255, 255))

        # Заголовок (чистый белый + плотная тень)
        y = card_top + 14 * S
        for line in title_lines:
            d.text((16 * S, y + 2), line, font=font_title, fill=(0, 0, 0, 220))
            d.text((16 * S, y), line, font=font_title, fill=(255, 255, 255, 255))
            y += title_lh

        # Выжимка (светло-ледяной цвет с высоким контрастом)
        if summary_lines:
            y += 6 * S
            for line in summary_lines:
                d.text((16 * S, y + 2), line, font=font_body, fill=(0, 0, 0, 200))
                d.text((16 * S, y), line, font=font_body, fill=(232, 240, 250, 255))
                y += body_lh

    overlay = _alpha_layer(overlay, draw_text_card)
    return overlay.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def _encode_gif(
    frames_rgb: list[Image.Image],
    durations: list[int],
    colors: int,
    dither: Image.Dither = Image.Dither.FLOYDSTEINBERG,
) -> bytes:
    """Кодирует кадры с общей адаптивной палитрой, чтобы GIF был компактным и без мерцания."""
    ref = frames_rgb[-1].quantize(colors=colors, method=Image.Quantize.MEDIANCUT)
    quantized = [
        f.quantize(palette=ref, dither=dither)
        for f in frames_rgb
    ]
    buf = io.BytesIO()
    quantized[0].save(
        buf,
        format="GIF",
        save_all=True,
        append_images=quantized[1:],
        duration=durations,
        loop=0,
        optimize=True,
        disposal=2,
    )
    return buf.getvalue()


def render_news_gif(item: NewsItem) -> bytes:
    """Создаёт 240x240 GIF: чистый фон → плавное появление с наложением → удержание."""
    bg = _prepare_news_bg(item).convert("RGBA")
    overlay = _build_news_overlay(item)

    fade_steps = max(2, config.GIF_FADE_FRAMES)
    frames: list[Image.Image] = [bg.convert("RGB")]
    durations: list[int] = [config.GIF_BG_HOLD_MS]

    alpha_band = overlay.split()[3]
    for idx in range(1, fade_steps + 1):
        t = idx / fade_steps
        eased = 1 - (1 - t) ** 2
        offset_y = int((1 - eased) * 14)

        frame_overlay = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        scaled_alpha = alpha_band.point(lambda a, k=eased: int(a * k))
        temp = overlay.copy()
        temp.putalpha(scaled_alpha)
        frame_overlay.alpha_composite(temp, dest=(0, offset_y))

        composed = Image.alpha_composite(bg, frame_overlay).convert("RGB")
        frames.append(composed)
        durations.append(config.GIF_END_HOLD_MS if idx == fade_steps else config.GIF_FRAME_MS)

    for colors in (96, 64, 48, 32):
        data = _encode_gif(frames, durations, colors=colors)
        if len(data) <= config.MAX_GIF_BYTES:
            return data

    # Если фото очень детальное — уменьшаем число кадров, чтобы GIF гарантированно влез и быстро загрузился
    compact_frames = [frames[0], frames[len(frames) // 2], frames[-1]]
    compact_durations = [durations[0], 160, durations[-1]]
    for colors in (64, 48, 32):
        data = _encode_gif(compact_frames, compact_durations, colors=colors)
        if len(data) <= config.MAX_GIF_BYTES:
            return data
    return data


def _format_price(value: float, reference: float | None = None) -> str:
    ref = abs(value if reference is None else reference)
    if ref >= 1000:
        return f"{value:,.1f}".replace(",", " ")
    if ref >= 10:
        return f"{value:.2f}"
    return f"{value:.3f}"


def render_moex_jpg(data: MoexChartData, ui_lang: str = "ru") -> bytes:
    """Рисует чёткий 240x240 JPEG-график биржи (с 2x сглаживанием и локализацией RU/EN/ZH)."""
    scale = 2
    w, h = SIZE * scale, SIZE * scale
    img = Image.new("RGBA", (w, h), (10, 14, 22, 255))

    is_up = data.change_abs >= 0
    accent = (34, 197, 94) if is_up else (239, 68, 68)

    # Градиент фона
    bg_draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        r = int(12 * (1 - t) + 7 * t)
        g = int(18 * (1 - t) + 10 * t)
        b = int(30 * (1 - t) + 17 * t)
        bg_draw.line((0, y, w, y), fill=(r, g, b, 255))

    use_cjk = ui_lang == "zh" or _has_cjk(data.title)
    font_title = _load_font(15 * scale, bold=True, cjk=use_cjk)
    font_chip = _load_font(10 * scale, bold=True, cjk=use_cjk)
    font_price = _load_font(29 * scale, bold=True)
    font_delta = _load_font(12 * scale, bold=True)
    font_small = _load_font(10 * scale, bold=False, cjk=use_cjk)

    # Заголовок, бейдж биржи/периода и текущая цена
    probe = ImageDraw.Draw(img)
    exch = getattr(data, "exchange", "MOEX") or "MOEX"
    tf_str = tr_timeframe(data.timeframe_label, ui_lang)
    chip_text = f"{exch} • {tf_str}"
    cw = probe.textbbox((0, 0), chip_text, font=font_chip)[2] + 16 * scale

    price_str = _format_price(data.last_price)
    sign = "+" if is_up else ""
    delta_str = f"{sign}{data.change_pct:.2f}%  ({sign}{_format_price(data.change_abs, data.last_price)})"
    dw = probe.textbbox((0, 0), delta_str, font=font_delta)[2] + 16 * scale

    # Бейдж периода (полупрозрачный фон)
    img = _alpha_layer(
        img,
        lambda d: d.rounded_rectangle(
            (w - cw - 12 * scale, 11 * scale, w - 12 * scale, 30 * scale),
            radius=7 * scale,
            fill=(30, 41, 59, 210),
        ),
    )

    # Плашка дельты (мягкая полупрозрачная заливка + яркая обводка)
    img = _alpha_layer(
        img,
        lambda d: d.rounded_rectangle(
            (14 * scale, 70 * scale, 14 * scale + dw, 92 * scale),
            radius=6 * scale,
            fill=(*accent, 42),
            outline=(*accent, 110),
            width=scale,
        ),
    )

    # Текст заголовка, цены и дельты поверх плашек
    def draw_header_text(d: ImageDraw.ImageDraw) -> None:
        d.text((14 * scale, 11 * scale), data.title, font=font_title, fill=(226, 232, 240, 255))
        d.text((w - cw - 4 * scale, 14 * scale), chip_text, font=font_chip, fill=(148, 163, 184, 255))
        d.text((14 * scale, 32 * scale), price_str, font=font_price, fill=(255, 255, 255, 255))
        d.text((22 * scale, 74 * scale), delta_str, font=font_delta, fill=(*accent, 255))

    img = _alpha_layer(img, draw_header_text)

    # Область графика
    x0, x1 = 14 * scale, w - 14 * scale
    y0, y1 = 114 * scale, 208 * scale
    chart_w = x1 - x0
    chart_h = y1 - y0

    # Тонкая горизонтальная сетка
    def draw_grid(d: ImageDraw.ImageDraw) -> None:
        for frac in (0.0, 0.5, 1.0):
            gy = int(y0 + frac * chart_h)
            d.line((x0, gy, x1, gy), fill=(255, 255, 255, 24), width=scale)

    img = _alpha_layer(img, draw_grid)

    # Масштабирование точек + защита от «прыжка» линии в начале при малом количестве точек
    pts_clean = list(data.points) if data.points else [data.open_price, data.last_price]
    if len(pts_clean) == 1:
        pts_clean = [data.open_price, pts_clean[0]]
    elif len(pts_clean) < 6:
        # Мягкая линейная интерполяция от open_price, чтобы линия не обрывалась резко слева
        interp = [data.open_price] + pts_clean
        pts_clean = []
        for idx_i in range(len(interp) - 1):
            a, b = interp[idx_i], interp[idx_i + 1]
            pts_clean.append(a)
            pts_clean.append((a + b) * 0.5)
        pts_clean.append(interp[-1])

    all_vals = pts_clean + [data.open_price]
    v_min = min(all_vals)
    v_max = max(all_vals)
    span = v_max - v_min
    if span < max(abs(v_max) * 0.002, 1e-6):
        span = max(abs(v_max) * 0.01, 1.0)
    pad = span * 0.14
    lo = v_min - pad
    hi = v_max + pad

    def to_xy(idx: int, val: float) -> tuple[float, float]:
        nx = idx / max(1, len(pts_clean) - 1)
        ny = (val - lo) / (hi - lo)
        return (x0 + nx * chart_w, y1 - ny * chart_h)

    # Пунктирная линия уровня открытия
    _, oy = to_xy(0, data.open_price)

    def draw_open_line(d: ImageDraw.ImageDraw) -> None:
        dash_x = x0
        while dash_x < x1:
            d.line(
                (dash_x, oy, min(dash_x + 6 * scale, x1), oy),
                fill=(148, 163, 184, 130),
                width=scale,
            )
            dash_x += 11 * scale

    img = _alpha_layer(img, draw_open_line)

    coords = [to_xy(i, v) for i, v in enumerate(pts_clean)]

    # Градиентная заливка под кривой
    fill_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fdraw = ImageDraw.Draw(fill_layer)
    poly = [(coords[0][0], y1)] + coords + [(coords[-1][0], y1)]
    fdraw.polygon(poly, fill=(*accent, 90))
    fmask = Image.new("L", (w, h), 0)
    mdraw = ImageDraw.Draw(fmask)
    for y in range(y0, y1 + 1):
        t = (y - y0) / max(1, chart_h)
        mdraw.line((x0, y, x1, y), fill=int(255 * (1 - t) ** 1.15))
    fill_layer.putalpha(
        Image.eval(fill_layer.split()[3], lambda a: a)
    )
    # Умножаем альфу полигона на вертикальный градиент
    poly_a = fill_layer.split()[3]
    masked_a = Image.composite(poly_a, Image.new("L", (w, h), 0), fmask)
    fill_layer.putalpha(masked_a)
    img = Image.alpha_composite(img, fill_layer)

    # Основная линия графика
    img = _alpha_layer(
        img,
        lambda d: d.line(coords, fill=(*accent, 255), width=int(2.6 * scale), joint="curve"),
    )

    # Светящаяся точка на последней цене
    lx, ly = coords[-1]
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(
        (lx - 11 * scale, ly - 11 * scale, lx + 11 * scale, ly + 11 * scale),
        fill=(*accent, 150),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(4 * scale))
    img = Image.alpha_composite(img, glow)
    img = _alpha_layer(
        img,
        lambda d: d.ellipse(
            (lx - 4 * scale, ly - 4 * scale, lx + 4 * scale, ly + 4 * scale),
            fill=(255, 255, 255, 255),
        ),
    )

    # Подписи MIN / MAX / время обновления
    def draw_labels(d: ImageDraw.ImageDraw) -> None:
        d.text(
            (x0, y0 - 14 * scale),
            f"MAX {_format_price(data.high_price)}",
            font=font_small,
            fill=(148, 163, 184, 215),
        )
        min_str = f"MIN {_format_price(data.low_price)}"
        mw = d.textbbox((0, 0), min_str, font=font_small)[2]
        d.text((x1 - mw, y1 + 7 * scale), min_str, font=font_small, fill=(148, 163, 184, 215))
        d.text((x0, y1 + 7 * scale), f"{tr(ui_lang, 'updated')} {data.updated_at}", font=font_small, fill=(100, 116, 139, 255))

    img = _alpha_layer(img, draw_labels)

    # Сначала композитим поверх тёмного фона, чтобы при convert("RGB") ничего не искажалось
    final_rgba = Image.new("RGBA", (w, h), (10, 14, 22, 255))
    final_rgba.alpha_composite(img)
    final = final_rgba.convert("RGB").resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    # SmallTV-Ultra декодирует только baseline JPEG с субдискретизацией 4:2:0 (subsampling=2),
    # а 4:4:4 (subsampling=0) игнорируется и не выводится на экран.
    buf = io.BytesIO()
    final.save(buf, format="JPEG", quality=90, subsampling=2, progressive=False, optimize=False)
    return buf.getvalue()


def _save_tv_jpeg(img_rgba: Image.Image) -> bytes:
    """Единый экспорт 240x240 baseline JPEG 4:2:0 для SmallTV-Ultra."""
    final_rgba = Image.new("RGBA", img_rgba.size, (10, 14, 22, 255))
    final_rgba.alpha_composite(img_rgba)
    final = final_rgba.convert("RGB").resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    final.save(buf, format="JPEG", quality=90, subsampling=2, progressive=False, optimize=False)
    return buf.getvalue()


def render_board_jpg(items: list[MoexChartData], board_title: str = "MOEX СВОДКА") -> bytes:
    """Сводка рынка 2×2: 4 тикера с мини-графиками, ценой и изменением в %."""
    scale = 2
    w, h = SIZE * scale, SIZE * scale
    img = Image.new("RGBA", (w, h), (9, 13, 21, 255))

    bg_draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        bg_draw.line(
            (0, y, w, y),
            fill=(int(12 * (1 - t) + 7 * t), int(18 * (1 - t) + 10 * t), int(30 * (1 - t) + 17 * t), 255),
        )

    use_cjk = _has_cjk(board_title) or any(_has_cjk(i.title) for i in items)
    font_hdr = _load_font(12 * scale, bold=True, cjk=use_cjk)
    font_time = _load_font(10 * scale, bold=False)
    font_tick = _load_font(11 * scale, bold=True, cjk=use_cjk)
    font_price = _load_font(15 * scale, bold=True)
    font_pct = _load_font(10 * scale, bold=True)

    updated = items[0].updated_at if items else "--:--"

    def draw_header(d: ImageDraw.ImageDraw) -> None:
        d.text((12 * scale, 10 * scale), board_title, font=font_hdr, fill=(226, 232, 240, 255))
        tw = d.textbbox((0, 0), updated, font=font_time)[2]
        d.text((w - tw - 12 * scale, 11 * scale), updated, font=font_time, fill=(148, 163, 184, 230))

    img = _alpha_layer(img, draw_header)

    pad = 10 * scale
    gap = 8 * scale
    top_y = 32 * scale
    card_w = (w - pad * 2 - gap) // 2
    card_h = (h - top_y - pad - gap) // 2

    for idx, data in enumerate(items[:4]):
        col = idx % 2
        row = idx // 2
        x0 = pad + col * (card_w + gap)
        y0 = top_y + row * (card_h + gap)
        x1 = x0 + card_w
        y1 = y0 + card_h

        is_up = data.change_abs >= 0
        accent = (34, 197, 94) if is_up else (239, 68, 68)
        sign = "+" if is_up else ""

        img = _alpha_layer(
            img,
            lambda d, bx0=x0, by0=y0, bx1=x1, by1=y1, ac=accent: d.rounded_rectangle(
                (bx0, by0, bx1, by1),
                radius=10 * scale,
                fill=(20, 27, 42, 225),
                outline=(*ac, 85),
                width=scale,
            ),
        )

        # Мини-график (спарклайн) — единая выровненная высота и вертикальный отступ во всех 4 плитках
        sx0, sx1 = x0 + 9 * scale, x1 - 9 * scale
        sy0, sy1 = y0 + 52 * scale, y1 - 10 * scale
        vals = data.points if len(data.points) >= 2 else [data.open_price, data.last_price]
        vmin, vmax = min(vals), max(vals)
        span = vmax - vmin
        if span < max(abs(vmax) * 0.002, 1e-6):
            span = max(abs(vmax) * 0.01, 1.0)
        pad_s = span * 0.15
        lo_s, hi_s = vmin - pad_s, vmax + pad_s
        coords = [
            (
                sx0 + (i / max(1, len(vals) - 1)) * (sx1 - sx0),
                sy1 - ((v - lo_s) / (hi_s - lo_s)) * (sy1 - sy0),
            )
            for i, v in enumerate(vals)
        ]

        img = _alpha_layer(
            img,
            lambda d, c=coords, by=sy1, ac=accent: d.polygon(
                [(c[0][0], by)] + c + [(c[-1][0], by)],
                fill=(*ac, 36),
            ),
        )
        img = _alpha_layer(
            img,
            lambda d, c=coords, ac=accent: d.line(c, fill=(*ac, 245), width=2 * scale, joint="curve"),
        )

        def draw_tile_text(
            d: ImageDraw.ImageDraw,
            bx0=x0,
            by0=y0,
            bx1=x1,
            dt=data,
            ac=accent,
            sg=sign,
            last_pt=coords[-1],
        ) -> None:
            d.text((bx0 + 9 * scale, by0 + 8 * scale), dt.title, font=font_tick, fill=(148, 163, 184, 255))
            # Точный формат: при ненулевом изменении меньше 0.05% показываем <0.1% вместо вводящего в заблуждение 0.0%
            if 0.0 < abs(dt.change_pct) < 0.05:
                pct_str = f"{sg}<0.1%"
            else:
                pct_str = f"{sg}{dt.change_pct:.2f}%"
            pw = d.textbbox((0, 0), pct_str, font=font_pct)[2]
            d.text((bx1 - pw - 8 * scale, by0 + 9 * scale), pct_str, font=font_pct, fill=(*ac, 255))
            d.text((bx0 + 9 * scale, by0 + 25 * scale), _format_price(dt.last_price), font=font_price, fill=(255, 255, 255, 255))
            lx, ly = last_pt
            d.ellipse((lx - 3 * scale, ly - 3 * scale, lx + 3 * scale, ly + 3 * scale), fill=(255, 255, 255, 255))

        img = _alpha_layer(img, draw_tile_text)

    return _save_tv_jpeg(img)


def render_alert_jpg(title: str, body: str, accent_name: str = "blue", ui_lang: str = "ru") -> bytes:
    """Карточка произвольного сообщения / уведомления из веб-пульта."""
    palettes = {
        "blue": (56, 189, 248),
        "green": (34, 197, 94),
        "red": (239, 68, 68),
        "amber": (245, 158, 11),
    }
    accent = palettes.get(accent_name, palettes["blue"])

    scale = 2
    w, h = SIZE * scale, SIZE * scale
    img = Image.new("RGBA", (w, h), (10, 14, 22, 255))
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((-40 * scale, -60 * scale, 200 * scale, 160 * scale), fill=(*accent, 85))
    glow = glow.filter(ImageFilter.GaussianBlur(28 * scale))
    img = Image.alpha_composite(img, glow)

    use_cjk = ui_lang == "zh" or _has_cjk(title) or _has_cjk(body)
    font_tag = _load_font(11 * scale, bold=True, cjk=use_cjk)
    font_title = _load_font(18 * scale, bold=True, cjk=use_cjk)
    font_body = _load_font(14 * scale, bold=False, cjk=use_cjk)

    tag_text = tr(ui_lang, "alert_tag")
    probe = ImageDraw.Draw(img)
    t_lines = _wrap_text(probe, title.strip() or tag_text, font_title, 204 * scale, 3)
    b_lines: list[str] = []
    if body.strip():
        for para in body.strip().splitlines():
            if len(b_lines) >= 5:
                break
            b_lines.extend(_wrap_text(probe, para, font_body, 204 * scale, 5 - len(b_lines)))
    tag_w = probe.textbbox((0, 0), tag_text, font=font_tag)[2] + 18 * scale

    def draw_card(d: ImageDraw.ImageDraw) -> None:
        d.rounded_rectangle((10 * scale, 10 * scale, w - 10 * scale, h - 10 * scale), radius=14 * scale, fill=(14, 20, 32, 195), outline=(*accent, 145), width=2 * scale)
        d.rounded_rectangle((20 * scale, 22 * scale, 20 * scale + tag_w, 41 * scale), radius=6 * scale, fill=(*accent, 55))
        d.text((29 * scale, 25 * scale), tag_text, font=font_tag, fill=(*accent, 255))
        y = 58 * scale
        for line in t_lines:
            d.text((20 * scale, y), line, font=font_title, fill=(255, 255, 255, 255))
            y += 23 * scale
        if b_lines:
            y += 10 * scale
            for line in b_lines:
                d.text((20 * scale, y), line, font=font_body, fill=(214, 224, 238, 245))
                y += 19 * scale

    img = _alpha_layer(img, draw_card)
    return _save_tv_jpeg(img)


def _draw_sparkle(d: ImageDraw.ImageDraw, x: int, y: int, r: int, color: tuple[int, int, int, int]) -> None:
    """Четырёхлучевая звёздочка-блик."""
    pts = [
        (x, y - r),
        (x + r // 3, y - r // 3),
        (x + r, y),
        (x + r // 3, y + r // 3),
        (x, y + r),
        (x - r // 3, y + r // 3),
        (x - r, y),
        (x - r // 3, y - r // 3),
    ]
    d.polygon(pts, fill=color)


def _draw_heart(d: ImageDraw.ImageDraw, cx: int, cy: int, r: int, color: tuple[int, int, int, int]) -> None:
    """Аккуратное сердечко."""
    d.ellipse((cx - r, cy - r, cx, cy), fill=color)
    d.ellipse((cx, cy - r, cx + r, cy), fill=color)
    d.polygon([(cx - r, cy - r // 3), (cx + r, cy - r // 3), (cx, cy + r)], fill=color)


def _draw_pet_props_2x(
    d: ImageDraw.ImageDraw,
    cx: int,
    by: int,
    mood: str,
    frame_idx: int,
    outline: tuple[int, int, int, int],
    ui_lang: str = "ru",
) -> None:
    """Анимированный реквизит и эмоции вокруг Быка / Медведя."""
    float_y = int(round(math.sin(frame_idx / 6.0 * math.tau) * 10))
    if mood == "bullish":
        mx, my = cx + 96, by - 64 + float_y
        coin_sym = {"en": "$", "zh": "¥"}.get(ui_lang, "₽")
        d.ellipse((mx - 20, my - 20, mx + 20, my + 20), fill=(250, 204, 21, 255), outline=(180, 120, 10, 255), width=4)
        d.ellipse((mx - 14, my - 14, mx + 14, my + 14), outline=(254, 240, 138, 255), width=2)
        d.text((mx - 7, my - 13), coin_sym, font=_load_font(22, bold=True, cjk=(ui_lang == "zh")), fill=(120, 68, 0, 255))
        _draw_sparkle(d, cx - 98, by - 58 - float_y, 12, (74, 222, 128, 255))
        _draw_sparkle(d, cx + 68, by - 98 + float_y // 2, 8, (250, 204, 21, 255))
    elif mood == "bearish":
        clx, cly = cx + 82, by - 88
        d.ellipse((clx - 34, cly - 14, clx + 12, cly + 14), fill=(100, 116, 139, 255))
        d.ellipse((clx - 14, cly - 26, clx + 34, cly + 12), fill=(148, 163, 184, 255))
        d.ellipse((clx + 10, cly - 12, clx + 46, cly + 14), fill=(120, 136, 158, 255))
        drop_off = (frame_idx * 10) % 30
        for dx in (-16, 4, 22):
            dy = cly + 16 + ((drop_off + (dx + 20)) % 30)
            d.line((clx + dx, dy, clx + dx - 3, dy + 11), fill=(96, 165, 250, 255), width=4)
    elif mood == "sleep":
        d.text((cx + 70, by - 80 - float_y), "Z", font=_load_font(26, bold=True), fill=(165, 180, 252, 255))
        d.text((cx + 96, by - 102 - float_y), "z", font=_load_font(18, bold=True), fill=(165, 180, 252, 255))
        _draw_sparkle(d, cx - 94, by - 76, 8, (199, 210, 254, 255))
    elif mood == "feed":
        kx, ky = cx + 88, by + 38
        d.arc((kx + 12, ky + 7, kx + 32, ky + 27), start=270, end=90, fill=(248, 250, 252, 255), width=5)
        d.rounded_rectangle((kx - 20, ky, kx + 20, ky + 38), radius=8, fill=(248, 250, 252, 255), outline=outline, width=4)
        d.rectangle((kx - 17, ky + 13, kx + 17, ky + 25), fill=(217, 119, 6, 255))
        for sx in (-8, 6):
            d.line((kx + sx, ky - 8 - float_y // 2, kx + sx + 4, ky - 24 - float_y // 2), fill=(241, 245, 249, 255), width=4)
    elif mood == "play":
        ty = by - 36 - abs(float_y) * 2
        d.line((cx + 96, ty - 18, cx + 96, ty + 40), fill=(74, 222, 128, 255), width=4)
        d.rounded_rectangle((cx + 84, ty - 4, cx + 108, ty + 26), radius=4, fill=(34, 197, 94, 255), outline=outline, width=3)
        _draw_sparkle(d, cx - 98, by - 50 + float_y, 10, (56, 189, 248, 255))
    elif mood == "pet":
        _draw_heart(d, cx + 88, by - 66 + float_y, 14, (244, 63, 94, 255))
        _draw_heart(d, cx - 88, by - 52 - float_y, 10, (251, 113, 133, 255))
    elif mood == "hungry":
        bx, by_m = cx + 90, by - 72 + float_y // 2
        d.ellipse((bx - 26, by_m - 18, bx + 26, by_m + 18), fill=(241, 245, 249, 255), outline=outline, width=3)
        d.ellipse((bx - 11, by_m - 7, bx + 11, by_m + 7), fill=(245, 158, 11, 255))


def _draw_eyes_2x(
    d: ImageDraw.ImageDraw,
    cx: int,
    eye_y: int,
    eye_dx: int,
    mood: str,
    blink: bool,
    outline: tuple[int, int, int, int],
    iris_neutral: tuple[int, int, int, int],
) -> None:
    """Выразительные аниме-глазки с бликами."""
    for sign in (-1, 1):
        ex = cx + sign * eye_dx
        if mood == "sleep":
            d.arc((ex - 15, eye_y - 6, ex + 15, eye_y + 12), start=15, end=165, fill=outline, width=5)
        elif mood in ("bullish", "pet", "play"):
            d.arc((ex - 15, eye_y - 12, ex + 15, eye_y + 13), start=195, end=345, fill=outline, width=6)
            if mood == "bullish":
                _draw_sparkle(d, ex + sign * 18, eye_y - 14, 7, (250, 204, 21, 255))
        elif blink:
            d.line((ex - 13, eye_y, ex + 13, eye_y), fill=outline, width=5)
        else:
            er = 13
            d.ellipse((ex - er, eye_y - er, ex + er, eye_y + er), fill=outline)
            iris_c = iris_neutral if mood == "neutral" else ((96, 165, 250, 255) if mood == "bearish" else (251, 191, 36, 255))
            d.chord((ex - er + 3, eye_y - er + 4, ex + er - 3, eye_y + er - 2), start=25, end=155, fill=iris_c)
            d.ellipse((ex - 7, eye_y - 8, ex - 1, eye_y - 2), fill=(255, 255, 255, 255))
            d.ellipse((ex + 3, eye_y + 2, ex + 7, eye_y + 6), fill=(235, 242, 255, 255))
            if mood in ("bearish", "hungry"):
                if sign == -1:
                    d.line((ex - 15, eye_y - 13, ex + 11, eye_y - 21), fill=outline, width=4)
                else:
                    d.line((ex - 11, eye_y - 21, ex + 15, eye_y - 13), fill=outline, width=4)


def _draw_evolution_accessories_2x(
    d: ImageDraw.ImageDraw,
    cx: int,
    by: int,
    level: int,
    mood: str,
    eye_y: int,
    outline: tuple[int, int, int, int],
) -> None:
    """Эволюция питомца по уровням: LV2 очки трейдера, LV3 золотая цепь, LV5 корона."""
    gold = (250, 204, 21, 255)
    gold_hi = (254, 240, 138, 255)
    gold_dark = (180, 120, 10, 255)

    # LV 3+: Золотая цепь трейдера на шее
    if level >= 3:
        chain_pts = [
            (cx - 32, by + 20),
            (cx - 22, by + 34),
            (cx - 8, by + 42),
            (cx + 8, by + 42),
            (cx + 22, by + 34),
            (cx + 32, by + 20),
        ]
        for px, py in chain_pts:
            d.ellipse((px - 7, py - 6, px + 7, py + 6), fill=gold, outline=gold_dark, width=2)
            d.ellipse((px - 3, py - 3, px + 1, py + 1), fill=gold_hi)
        # Маленький золотой медальон по центру
        d.ellipse((cx - 8, by + 39, cx + 8, by + 55), fill=gold, outline=gold_dark, width=2)
        d.ellipse((cx - 4, by + 43, cx + 2, by + 49), fill=gold_hi)

    # LV 2+: Стильные тёмные очки трейдера (снимаются только во сне)
    if level >= 2 and mood != "sleep":
        lens = (18, 24, 38, 242)
        frame = (245, 196, 40, 255) if level >= 5 else (30, 41, 59, 255)
        # Дужки и перемычка
        d.line((cx - 64, eye_y - 2, cx - 44, eye_y - 4), fill=frame, width=4)
        d.line((cx + 44, eye_y - 4, cx + 64, eye_y - 2), fill=frame, width=4)
        d.line((cx - 8, eye_y - 4, cx + 8, eye_y - 4), fill=frame, width=5)
        # Левая и правая линзы с косым бликом
        for sx in (-1, 1):
            lx0 = cx + (sx * 28) - 20
            lx1 = cx + (sx * 28) + 20
            d.rounded_rectangle((lx0, eye_y - 14, lx1, eye_y + 12), radius=7, fill=lens, outline=frame, width=3)
            d.line((lx0 + 7, eye_y + 6, lx0 + 18, eye_y - 8), fill=(186, 230, 253, 210), width=4)
            d.line((lx0 + 17, eye_y + 7, lx0 + 25, eye_y - 3), fill=(186, 230, 253, 150), width=2)

    # LV 5+: Золотая корона с самоцветами на макушке
    if level >= 5:
        cy_top = by - 76
        crown_pts = [
            (cx - 28, cy_top + 10),
            (cx - 32, cy_top - 18),
            (cx - 12, cy_top - 4),
            (cx, cy_top - 28),
            (cx + 12, cy_top - 4),
            (cx + 32, cy_top - 18),
            (cx + 28, cy_top + 10),
        ]
        d.polygon(crown_pts, fill=gold)
        d.line(crown_pts + [crown_pts[0]], fill=gold_dark, width=4, joint="curve")
        d.rounded_rectangle((cx - 28, cy_top + 4, cx + 28, cy_top + 14), radius=4, fill=gold_hi, outline=gold_dark, width=3)
        # Самоцветы: рубин по центру, изумруды по бокам
        d.ellipse((cx - 5, cy_top - 4, cx + 5, cy_top + 6), fill=(239, 68, 68, 255), outline=outline, width=2)
        d.ellipse((cx - 21, cy_top, cx - 13, cy_top + 8), fill=(34, 197, 94, 255), outline=outline, width=2)
        d.ellipse((cx + 13, cy_top, cx + 21, cy_top + 8), fill=(34, 197, 94, 255), outline=outline, width=2)


def _draw_chibi_bull_2x(
    base: Image.Image,
    cx: int,
    cy: int,
    mood: str,
    frame_idx: int,
    accent: tuple[int, int, int],
    ui_lang: str = "ru",
    level: int = 1,
) -> Image.Image:
    """Чиби-БЫК трейдер (2× 480×480): золотисто-каштановый, рога, колечко в носу, галстук."""
    phase = math.sin(frame_idx / 6.0 * math.tau)
    bob = int(round(-abs(math.sin(frame_idx / 6.0 * math.pi)) * 11)) if mood in ("bullish", "play") else int(round(phase * 4))
    if mood == "sleep":
        bob = int(round(phase * 2))
    blink = frame_idx == 4 and mood not in ("sleep", "pet", "bullish")
    by = cy + bob

    fur = (212, 130, 68, 255)
    fur_hi = (234, 158, 96, 255)
    fur_shade = (176, 98, 44, 255)
    muzzle = (255, 214, 178, 255)
    muzzle_shade = (238, 186, 146, 255)
    horn = (252, 245, 228, 255)
    horn_shade = (226, 212, 186, 255)
    hoof = (64, 46, 42, 255)
    outline = (38, 26, 24, 255)
    blush = (255, 146, 156, 255)
    tie_main = (*accent, 255)
    tie_dark = (max(0, accent[0] - 40), max(0, accent[1] - 40), max(0, accent[2] - 40), 255)

    def draw_bull(d: ImageDraw.ImageDraw) -> None:
        sh_rx = 78 - max(0, -bob) * 2
        d.ellipse((cx - sh_rx, cy + 78, cx + sh_rx, cy + 98), fill=(6, 10, 18, 135))

        # Хвостик с кисточкой (весело машет)
        sway = int(round(math.sin(frame_idx / 6.0 * math.tau + 0.5) * 14))
        t_pts = [(cx + 50, by + 56), (cx + 80, by + 44), (cx + 94 + sway, by + 16)]
        d.line(t_pts, fill=outline, width=12, joint="curve")
        d.line(t_pts, fill=fur_shade, width=6, joint="curve")
        tx, ty = t_pts[-1]
        d.ellipse((tx - 12, ty - 14, tx + 12, ty + 10), fill=hoof, outline=outline, width=4)

        # Крепкое тельце бычка
        d.rounded_rectangle((cx - 58, by + 6, cx + 58, by + 88), radius=40, fill=fur_shade, outline=outline, width=5)
        d.rounded_rectangle((cx - 55, by + 8, cx + 55, by + 78), radius=36, fill=fur)
        d.rounded_rectangle((cx - 58, by + 6, cx + 58, by + 88), radius=40, outline=outline, width=5)
        # Белая рубашка и галстук
        d.ellipse((cx - 32, by + 18, cx + 32, by + 76), fill=(250, 250, 252, 255))
        d.polygon([(cx - 10, by + 24), (cx + 10, by + 24), (cx + 15, by + 62), (cx, by + 74), (cx - 15, by + 62)], fill=tie_main, outline=outline)
        d.polygon([(cx, by + 24), (cx + 10, by + 24), (cx + 15, by + 62), (cx, by + 74)], fill=tie_dark)
        d.rounded_rectangle((cx - 10, by + 18, cx + 10, by + 31), radius=5, fill=tie_main, outline=outline, width=3)

        # Копытца на столе
        for px in (cx - 34, cx + 34):
            d.rounded_rectangle((px - 18, by + 70, px + 18, by + 92), radius=10, fill=hoof, outline=outline, width=4)
            d.line((px, by + 78, px, by + 90), fill=(110, 86, 78, 255), width=3)

        # Ушки по бокам
        for sign in (-1, 1):
            ex = cx + sign * 74
            d.ellipse((ex - 20, by - 46, ex + 20, by - 22), fill=fur, outline=outline, width=4)
            d.ellipse((ex - 11, by - 40, ex + 11, by - 28), fill=(244, 152, 168, 255))

        # Изогнутые рожки цвета слоновой кости (символ бычьего рынка!)
        for sign in (-1, 1):
            horn_pts = [
                (cx + sign * 42, by - 58),
                (cx + sign * 68, by - 72),
                (cx + sign * 76, by - 96),
                (cx + sign * 58, by - 82),
                (cx + sign * 30, by - 68),
            ]
            d.polygon(horn_pts, fill=horn)
            d.line(horn_pts + [horn_pts[0]], fill=outline, width=5, joint="curve")
            d.line([(cx + sign * 44, by - 62), (cx + sign * 66, by - 76)], fill=horn_shade, width=4)

        # Голова бычка
        d.ellipse((cx - 74, by - 72, cx + 74, by + 30), fill=fur_shade, outline=outline, width=5)
        d.ellipse((cx - 70, by - 69, cx + 70, by + 20), fill=fur)
        d.ellipse((cx - 42, by - 65, cx + 42, by - 42), fill=fur_hi)
        d.ellipse((cx - 74, by - 72, cx + 74, by + 30), outline=outline, width=5)

        # Задорный чубчик между рогами
        tuft = [(cx - 18, by - 68), (cx - 6, by - 86), (cx + 2, by - 74), (cx + 12, by - 88), (cx + 20, by - 68)]
        d.polygon(tuft, fill=hoof, outline=outline)

        # Румянец
        if mood in ("bullish", "pet", "feed", "play", "neutral"):
            d.ellipse((cx - 60, by - 14, cx - 38, by + 2), fill=blush)
            d.ellipse((cx + 38, by - 14, cx + 60, by + 2), fill=blush)

        # Глазки
        _draw_eyes_2x(d, cx, by - 28, 28, mood, blink, outline, (74, 222, 128, 255))

        # Широкая милая бычья мордочка + золотое колечко в носу
        d.rounded_rectangle((cx - 42, by - 10, cx + 42, by + 32), radius=20, fill=muzzle_shade, outline=outline, width=4)
        d.rounded_rectangle((cx - 39, by - 8, cx + 39, by + 24), radius=17, fill=muzzle)
        d.rounded_rectangle((cx - 42, by - 10, cx + 42, by + 32), radius=20, outline=outline, width=4)
        # Ноздри
        d.ellipse((cx - 22, by - 1, cx - 10, by + 9), fill=outline)
        d.ellipse((cx + 10, by - 1, cx + 22, by + 9), fill=outline)
        # Улыбка / эмоция
        if mood in ("bearish", "hungry"):
            d.arc((cx - 14, by + 16, cx + 14, by + 28), start=195, end=345, fill=outline, width=4)
        elif mood == "feed":
            d.chord((cx - 12, by + 12, cx + 12, by + 28), start=0, end=180, fill=(239, 68, 94, 255), outline=outline, width=3)
        else:
            d.arc((cx - 14, by + 10, cx + 14, by + 25), start=15, end=165, fill=outline, width=4)
        # Золотое колечко в носу
        d.arc((cx - 12, by + 4, cx + 12, by + 26), start=330, end=210, fill=(250, 204, 21, 255), width=5)

        _draw_evolution_accessories_2x(d, cx, by, level, mood, by - 28, outline)
        _draw_pet_props_2x(d, cx, by, mood, frame_idx, outline, ui_lang=ui_lang)

    return _alpha_layer(base, draw_bull)


def _draw_chibi_bear_2x(
    base: Image.Image,
    cx: int,
    cy: int,
    mood: str,
    frame_idx: int,
    accent: tuple[int, int, int],
    ui_lang: str = "ru",
    level: int = 1,
) -> Image.Image:
    """Чиби-МЕДВЕДЬ трейдер (2× 480×480): шоколадный мишка с круглыми ушками и красным галстуком."""
    phase = math.sin(frame_idx / 6.0 * math.tau)
    bob = int(round(phase * 3))
    if mood in ("bullish", "play"):
        bob = int(round(-abs(math.sin(frame_idx / 6.0 * math.pi)) * 9))
    blink = frame_idx == 4 and mood not in ("sleep", "pet", "bullish")
    by = cy + bob

    fur = (138, 90, 62, 255)
    fur_hi = (164, 114, 84, 255)
    fur_shade = (104, 64, 44, 255)
    cream = (242, 218, 192, 255)
    ear_inner = (212, 162, 134, 255)
    outline = (34, 22, 20, 255)
    blush = (238, 128, 142, 255)
    tie_main = (*accent, 255)
    tie_dark = (max(0, accent[0] - 40), max(0, accent[1] - 40), max(0, accent[2] - 40), 255)

    def draw_bear(d: ImageDraw.ImageDraw) -> None:
        sh_rx = 80 - max(0, -bob) * 2
        d.ellipse((cx - sh_rx, cy + 78, cx + sh_rx, cy + 98), fill=(6, 10, 18, 135))

        # Маленький пушистый хвостик-помпон
        sway = int(round(phase * 5))
        d.ellipse((cx + 46, by + 56 + sway // 2, cx + 74, by + 82 + sway // 2), fill=fur_shade, outline=outline, width=4)

        # Уютное пухлое тельце мишки
        d.rounded_rectangle((cx - 60, by + 6, cx + 60, by + 88), radius=42, fill=fur_shade, outline=outline, width=5)
        d.rounded_rectangle((cx - 57, by + 8, cx + 57, by + 78), radius=38, fill=fur)
        d.rounded_rectangle((cx - 60, by + 6, cx + 60, by + 88), radius=42, outline=outline, width=5)
        # Светлый животик-рубашка и галстук
        d.ellipse((cx - 34, by + 18, cx + 34, by + 78), fill=cream)
        d.polygon([(cx - 10, by + 24), (cx + 10, by + 24), (cx + 15, by + 62), (cx, by + 74), (cx - 15, by + 62)], fill=tie_main, outline=outline)
        d.polygon([(cx, by + 24), (cx + 10, by + 24), (cx + 15, by + 62), (cx, by + 74)], fill=tie_dark)
        d.rounded_rectangle((cx - 10, by + 18, cx + 10, by + 31), radius=5, fill=tie_main, outline=outline, width=3)

        # Пухлые медвежьи лапки с подушечками
        for px in (cx - 36, cx + 36):
            d.rounded_rectangle((px - 19, by + 68, px + 19, by + 92), radius=12, fill=fur, outline=outline, width=4)
            d.ellipse((px - 10, by + 76, px + 10, by + 88), fill=cream)

        # Круглые медвежьи ушки
        ear_drop = 8 if mood in ("bearish", "hungry") else 0
        for sign in (-1, 1):
            ex = cx + sign * 56
            ey = by - 58 + ear_drop
            d.ellipse((ex - 24, ey - 24, ex + 24, ey + 24), fill=fur, outline=outline, width=5)
            d.ellipse((ex - 13, ey - 13, ex + 13, ey + 13), fill=ear_inner)

        # Голова мишки
        d.ellipse((cx - 76, by - 72, cx + 76, by + 32), fill=fur_shade, outline=outline, width=5)
        d.ellipse((cx - 72, by - 69, cx + 72, by + 22), fill=fur)
        d.ellipse((cx - 44, by - 65, cx + 44, by - 42), fill=fur_hi)
        d.ellipse((cx - 76, by - 72, cx + 76, by + 32), outline=outline, width=5)

        # Румянец
        if mood in ("bullish", "pet", "feed", "play", "neutral"):
            d.ellipse((cx - 60, by - 10, cx - 38, by + 5), fill=blush)
            d.ellipse((cx + 38, by - 10, cx + 60, by + 5), fill=blush)

        # Глазки
        _draw_eyes_2x(d, cx, by - 24, 28, mood, blink, outline, (96, 165, 250, 255))

        # Кремовая мордочка мишки + носик-пуговка
        d.ellipse((cx - 34, by - 10, cx + 34, by + 28), fill=cream, outline=outline, width=3)
        d.ellipse((cx - 11, by - 5, cx + 11, by + 7), fill=outline)
        d.ellipse((cx - 6, by - 3, cx - 1, by + 1), fill=(140, 120, 114, 255))
        d.line((cx, by + 7, cx, by + 14), fill=outline, width=4)
        if mood in ("bearish", "hungry"):
            d.arc((cx - 14, by + 14, cx + 14, by + 26), start=195, end=345, fill=outline, width=4)
        elif mood == "feed":
            d.chord((cx - 11, by + 11, cx + 11, by + 26), start=0, end=180, fill=(239, 68, 94, 255), outline=outline, width=3)
        else:
            d.arc((cx - 14, by + 8, cx, by + 19), start=10, end=170, fill=outline, width=4)
            d.arc((cx, by + 8, cx + 14, by + 19), start=10, end=170, fill=outline, width=4)

        _draw_evolution_accessories_2x(d, cx, by, level, mood, by - 24, outline)
        _draw_pet_props_2x(d, cx, by, mood, frame_idx, outline, ui_lang=ui_lang)

    return _alpha_layer(base, draw_bear)


def render_pet_gif(
    pet_snap: dict,
    moex_change_pct: float | None = None,
    moex_price: float | None = None,
    speed_pct_per_hour: float | None = None,
    character: str = "auto",
    anim_speed: str = "fast",
    ui_lang: str = "ru",
    ticker_title: str = "IMOEX",
) -> bytes:
    """Анимированный 240×240 GIF биржевого тамагочи (Бык / Медведь) с крупным %, скоростью и локализацией."""
    scale = 2
    w, h = SIZE * scale, SIZE * scale

    mood = pet_snap.get("mood", "neutral")
    level = pet_snap.get("level", 1)
    mood_label = tr_mood(mood, ui_lang)

    # Выбираем персонажа: Авто -> Бык при росте (>= 0%), Медведь при падении (< 0%)
    if character in ("bull", "bear"):
        species = character
    elif moex_change_pct is not None:
        species = "bear" if moex_change_pct < 0 else "bull"
    else:
        species = "bear" if mood == "bearish" else "bull"

    is_up = (moex_change_pct is None) or (moex_change_pct >= 0)
    market_color = (34, 197, 94) if is_up else (239, 68, 68)

    accent_by_mood = {
        "bullish": (34, 197, 94),
        "bearish": (239, 68, 68),
        "sleep": (129, 140, 248),
        "hungry": (245, 158, 11),
        "feed": (245, 158, 11),
        "play": (56, 189, 248),
        "pet": (244, 63, 94),
        "neutral": market_color,
    }
    accent = accent_by_mood.get(mood, market_color)

    # 1. Фон комнаты с 3 динамическими состояниями рынка (Спокойный / Памп / Дамп)
    bg = Image.new("RGBA", (w, h), (10, 14, 24, 255))
    bdraw = ImageDraw.Draw(bg)
    pct_val = 0.0 if moex_change_pct is None else float(moex_change_pct)
    market_regime = "pump" if pct_val >= 0.8 else ("dump" if pct_val <= -0.8 else "calm")
    if market_regime == "pump":
        top_c, bot_c = (8, 42, 34), (6, 16, 18)
    elif market_regime == "dump":
        top_c, bot_c = (44, 12, 24), (12, 8, 16)
    else:
        top_c, bot_c = (14, 22, 40), (8, 11, 20)
    for y in range(h):
        t = y / (h - 1)
        bdraw.line(
            (0, y, w, y),
            fill=(
                int(top_c[0] * (1 - t) + bot_c[0] * t),
                int(top_c[1] * (1 - t) + bot_c[1] * t),
                int(top_c[2] * (1 - t) + bot_c[2] * t),
                255,
            ),
        )

    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse((95, 120, 395, 365), fill=(*accent, 75 if market_regime != "calm" else 52))
    bg = Image.alpha_composite(bg, glow.filter(ImageFilter.GaussianBlur(34)))

    # Стол и мини-ноутбук слева
    def draw_desk(d: ImageDraw.ImageDraw) -> None:
        d.rectangle((0, 336, w, 360), fill=(30, 38, 56, 240))
        d.line((0, 336, w, 336), fill=(148, 163, 184, 80), width=2)
        d.rectangle((0, 360, w, h), fill=(10, 14, 22, 250))

        d.rounded_rectangle((20, 272, 102, 330), radius=8, fill=(20, 27, 42, 250), outline=(71, 85, 105, 220), width=3)
        d.rounded_rectangle((26, 278, 96, 324), radius=4, fill=(10, 16, 28, 255))
        candles = [(36, 306, 318, True), (48, 300, 314, True), (60, 304, 316, False), (72, 292, 308, True), (84, 284, 302, True)]
        if not is_up:
            candles = [(36, 284, 298, False), (48, 292, 306, False), (60, 288, 302, True), (72, 298, 314, False), (84, 304, 320, False)]
        for cx_c, y_hi, y_lo, up in candles:
            col = (34, 197, 94, 255) if up else (239, 68, 68, 255)
            d.line((cx_c, y_hi - 5, cx_c, y_lo + 4), fill=col, width=2)
            d.rectangle((cx_c - 3, y_hi, cx_c + 3, y_lo), fill=col)
        d.rounded_rectangle((14, 330, 112, 338), radius=4, fill=(51, 65, 85, 255))

    bg = _alpha_layer(bg, draw_desk)

    use_cjk = ui_lang == "zh" or _has_cjk(ticker_title)
    font_big_pct = _load_font(26 * scale, bold=True)
    font_speed = _load_font(12 * scale, bold=True, cjk=use_cjk)
    font_meta = _load_font(10 * scale, bold=True, cjk=use_cjk)
    font_sub = _load_font(10 * scale, bold=True, cjk=use_cjk)

    # Верхний HUD: КРУПНЫЙ процент роста + СКОРОСТЬ + выбранный индекс + БЫК/МЕДВЕДЬ LV
    def draw_hud(d: ImageDraw.ImageDraw) -> None:
        role_label = tr(ui_lang, "bull" if species == "bull" else "bear")
        short_tick = (ticker_title or "IMOEX")[:10]
        top_left_caption = f"{short_tick} • {role_label} LV {level}"
        d.text((14 * scale, 8 * scale), top_left_caption, font=font_meta, fill=(148, 163, 184, 255))

        if moex_change_pct is not None:
            sign = "+" if moex_change_pct >= 0 else ""
            pct_str = f"{sign}{moex_change_pct:.2f}%"
        else:
            pct_str = "+0.00%"
        d.text((12 * scale, 22 * scale), pct_str, font=font_big_pct, fill=(*market_color, 255))

        spd = 0.0 if speed_pct_per_hour is None else speed_pct_per_hour
        spd_arrow = "▲" if spd >= 0 else "▼"
        spd_col = (34, 197, 94) if spd >= 0 else (239, 68, 68)
        spd_text = f"{spd_arrow} {abs(spd):.2f}{tr(ui_lang, 'per_hour')}"
        sw = d.textbbox((0, 0), spd_text, font=font_speed)[2] + 16 * scale
        d.rounded_rectangle(
            (w - sw - 10 * scale, 26 * scale, w - 10 * scale, 49 * scale),
            radius=8 * scale,
            fill=(*spd_col, 42),
            outline=(*spd_col, 145),
            width=scale,
        )
        d.text((w - sw - 2 * scale, 30 * scale), spd_text, font=font_speed, fill=(*spd_col, 255))
        spd_cap = tr(ui_lang, "speed")
        scw = d.textbbox((0, 0), spd_cap, font=font_meta)[2]
        d.text((w - scw - 14 * scale, 8 * scale), spd_cap, font=font_meta, fill=(148, 163, 184, 230))

        if mood_label:
            mw = d.textbbox((0, 0), mood_label, font=font_sub)[2]
            d.text(((w - mw) // 2, 184 * scale), mood_label, font=font_sub, fill=(*accent, 245))

        bars = [
            (tr(ui_lang, "stat_hunger"), int(pet_snap.get("hunger", 0)), (250, 204, 21)),
            (tr(ui_lang, "stat_happy"), int(pet_snap.get("happy", 0)), (244, 114, 182)),
            (tr(ui_lang, "stat_energy"), int(pet_snap.get("energy", 0)), (56, 189, 248)),
        ]
        bar_w = 64 * scale
        gap = 12 * scale
        start_x = (w - (bar_w * 3 + gap * 2)) // 2
        for i, (lbl, val, col) in enumerate(bars):
            bx = start_x + i * (bar_w + gap)
            d.text((bx, 202 * scale), lbl, font=font_meta, fill=(148, 163, 184, 255))
            pct_text = f"{val}"
            pw = d.textbbox((0, 0), pct_text, font=font_meta)[2]
            d.text((bx + bar_w - pw, 202 * scale), pct_text, font=font_meta, fill=(226, 232, 240, 255))
            d.rounded_rectangle((bx, 218 * scale, bx + bar_w, 226 * scale), radius=4 * scale, fill=(30, 41, 59, 240))
            fill_w = max(8 * scale, int(bar_w * max(0, min(100, val)) / 100))
            d.rounded_rectangle((bx, 218 * scale, bx + fill_w, 226 * scale), radius=4 * scale, fill=(*col, 255))

    bg = _alpha_layer(bg, draw_hud)

    # Скорость кадров GIF (быстрее при выборе fast и/или резком движении рынка)
    base_ms = {"fast": 115, "normal": 165, "slow": 240}.get(anim_speed, 115)
    if speed_pct_per_hour is not None and abs(speed_pct_per_hour) >= 0.8:
        base_ms = max(85, int(base_ms * 0.82))
    durations = [base_ms, base_ms, base_ms, base_ms, max(75, base_ms - 25), base_ms]

    draw_fn = _draw_chibi_bull_2x if species == "bull" else _draw_chibi_bear_2x
    frames: list[Image.Image] = []
    # 6 бесшовных кадров (все фазы ровно 2π * fidx / 6) + фоновые эффекты пампа/дампа и реакции на уход!
    for fidx in range(6):
        frame_hi = draw_fn(bg, cx=w // 2 + 12, cy=252, mood=mood, frame_idx=fidx, accent=accent, ui_lang=ui_lang, level=level)

        def draw_pet_fx(d: ImageDraw.ImageDraw, fi=fidx) -> None:
            # Фоновые частицы пампа (золотые стрелки вверх) / дампа (капли вниз) — бесшовный шаг!
            if market_regime == "pump":
                for k, px_k in enumerate((38, 134, 360, 428)):
                    py_k = 280 - ((fi * 36 + k * 54) % 216)
                    d.text((px_k, py_k), "▲", font=font_meta, fill=(74, 222, 128, 170))
            elif market_regime == "dump":
                for k, px_k in enumerate((42, 144, 368, 434)):
                    py_k = 72 + ((fi * 36 + k * 54) % 216)
                    d.line((px_k, py_k, px_k - 4, py_k + 14), fill=(248, 113, 113, 155), width=3)

            # Яркая анимация реакции на действия «Погладить / Покормить / Поиграть»
            if mood == "pet":
                for k, (hx, hy0) in enumerate(((164, 150), (324, 142), (242, 116))):
                    hy = hy0 - ((fi * 16 + k * 24) % 96) // 2
                    d.ellipse((hx - 8, hy - 6, hx, hy + 2), fill=(244, 63, 94, 235))
                    d.ellipse((hx, hy - 6, hx + 8, hy + 2), fill=(244, 63, 94, 235))
                    d.polygon([(hx - 8, hy), (hx + 8, hy), (hx, hy + 11)], fill=(244, 63, 94, 235))
            elif mood == "feed":
                for k, (fx, fy0) in enumerate(((152, 166), (332, 154))):
                    fy = fy0 - ((fi * 14 + k * 28) % 84) // 2
                    d.rounded_rectangle((fx - 12, fy - 8, fx + 12, fy + 10), radius=5, fill=(245, 158, 11, 240), outline=(255, 255, 255, 210), width=2)
                    d.text((fx - 8, fy - 6), "+XP", font=font_meta, fill=(10, 14, 22, 255))
            elif mood == "play":
                for k, (sx, sy) in enumerate(((144, 146), (344, 138), (246, 112))):
                    r_sp = 10 if (fi + k) % 2 == 0 else 5
                    d.line((sx - r_sp, sy, sx + r_sp, sy), fill=(56, 189, 248, 240), width=3)
                    d.line((sx, sy - r_sp, sx, sy + r_sp), fill=(250, 204, 21, 240), width=3)

        frame_hi = _alpha_layer(frame_hi, draw_pet_fx)
        frame_rgb = frame_hi.convert("RGB").resize((SIZE, SIZE), Image.Resampling.LANCZOS)
        frames.append(frame_rgb)

    for colors in (128, 96, 64, 48):
        data = _encode_gif(frames, durations, colors=colors, dither=Image.Dither.NONE)
        if len(data) <= config.MAX_GIF_BYTES:
            return data
    return _encode_gif(frames[::2], [base_ms * 2] * 3, colors=48, dither=Image.Dither.NONE)


def composite_toast_overlay(
    base_rgb: Image.Image,
    title: str,
    body: str,
    accent_name: str = "blue",
    ui_lang: str = "ru",
) -> bytes:
    """Накладывает единый стильный Toast-баннер прямо поверх текущего активного кадра кубика (240×240)."""
    palettes = {
        "blue": (56, 189, 248),
        "green": (34, 197, 94),
        "red": (239, 68, 68),
        "amber": (245, 158, 11),
    }
    accent = palettes.get(accent_name, palettes["blue"])
    scale = 2
    w, h = SIZE * scale, SIZE * scale
    img = base_rgb.convert("RGBA").resize((w, h), Image.Resampling.LANCZOS)

    use_cjk = ui_lang == "zh" or _has_cjk(title) or _has_cjk(body)
    font_tag = _load_font(10 * scale, bold=True, cjk=use_cjk)
    font_title = _load_font(15 * scale, bold=True, cjk=use_cjk)
    font_body = _load_font(12 * scale, bold=False, cjk=use_cjk)

    probe = ImageDraw.Draw(img)
    t_lines = _wrap_text(probe, title.strip() or tr(ui_lang, "alert_tag"), font_title, 196 * scale, 2)
    b_lines = _wrap_text(probe, body.strip(), font_body, 196 * scale, 3) if body.strip() else []

    card_h = (32 + len(t_lines) * 19 + (len(b_lines) * 15 + 6 if b_lines else 0)) * scale
    card_y0 = max(12 * scale, h - card_h - 12 * scale)

    def draw_toast(d: ImageDraw.ImageDraw) -> None:
        # Мягкое затемнение под баннером
        d.rectangle((0, card_y0 - 20 * scale, w, h), fill=(4, 8, 16, 115))
        # Карточка-баннер с цветной левой полосой
        d.rounded_rectangle(
            (10 * scale, card_y0, w - 10 * scale, h - 10 * scale),
            radius=12 * scale,
            fill=(10, 16, 28, 238),
            outline=(*accent, 195),
            width=2 * scale,
        )
        d.rounded_rectangle(
            (10 * scale, card_y0 + 10 * scale, 15 * scale, h - 20 * scale),
            radius=3 * scale,
            fill=(*accent, 255),
        )
        d.text((22 * scale, card_y0 + 8 * scale), tr(ui_lang, "alert_tag"), font=font_tag, fill=(*accent, 255))
        y = card_y0 + 23 * scale
        for line in t_lines:
            d.text((22 * scale, y), line, font=font_title, fill=(248, 250, 252, 255))
            y += 19 * scale
        if b_lines:
            y += 3 * scale
            for line in b_lines:
                d.text((22 * scale, y), line, font=font_body, fill=(203, 213, 225, 255))
                y += 15 * scale

    img = _alpha_layer(img, draw_toast)
    return _save_tv_jpeg(img)


def image_bytes_to_rgb565(image_bytes: bytes) -> bytes:
    """Конвертирует JPEG/PNG в чистый 240x240 RGB565 (big-endian, 115200 байт) для прямой отправки в ОЗУ кубика."""
    with Image.open(io.BytesIO(image_bytes)) as im:
        rgb = im.convert("RGB")
        if rgb.size != (SIZE, SIZE):
            rgb = ImageOps.fit(rgb, (SIZE, SIZE), method=Image.Resampling.LANCZOS)
        raw = rgb.tobytes()
    out = bytearray(SIZE * SIZE * 2)
    j = 0
    for i in range(0, len(raw), 3):
        v = ((raw[i] & 0xF8) << 8) | ((raw[i + 1] & 0xFC) << 3) | (raw[i + 2] >> 3)
        out[j] = v >> 8
        out[j + 1] = v & 0xFF
        j += 2
    return bytes(out)


def render_weather_gif(data, ui_lang: str = "ru") -> bytes:
    """Minecraft Survival + HUD: анимированная 240×240 погода (6 живых биомов, световой день, хотбар)."""
    from weather_mc import render_minecraft_weather_gif
    return render_minecraft_weather_gif(data, ui_lang=ui_lang, encode_gif_fn=_encode_gif)


def render_radar_gif(data, ui_lang: str = "ru") -> bytes:
    """Полноэкранный 240×240 радар осадков с реальной картой города и дрейфующими фронтами."""
    from weather_mc import render_radar_gif as _mc_radar
    return _mc_radar(data, ui_lang=ui_lang, encode_gif_fn=_encode_gif)


def _render_weather_gif_legacy(data, ui_lang: str = "ru") -> bytes:
    scale = 2
    w, h = SIZE * scale, SIZE * scale
    cat = getattr(data, "category", "partly_cloudy")
    is_day = bool(getattr(data, "is_day", True))

    sky_palettes = {
        "clear": ((22, 108, 198), (12, 34, 68)) if is_day else ((10, 18, 46), (6, 10, 22)),
        "partly_cloudy": ((28, 84, 152), (12, 26, 52)) if is_day else ((14, 22, 48), (8, 12, 24)),
        "cloudy": ((42, 56, 78), (14, 20, 34)),
        "fog": ((54, 68, 86), (18, 24, 38)),
        "rain": ((18, 42, 78), (8, 14, 28)),
        "storm": ((28, 18, 58), (8, 10, 24)),
        "snow": ((24, 48, 86), (10, 18, 36)),
    }
    top_c, bot_c = sky_palettes.get(cat, sky_palettes["partly_cloudy"])

    base = Image.new("RGBA", (w, h), (*top_c, 255))
    bdraw = ImageDraw.Draw(base)
    for y in range(h):
        t = y / (h - 1)
        bdraw.line(
            (0, y, w, y),
            fill=(
                int(top_c[0] * (1 - t) + bot_c[0] * t),
                int(top_c[1] * (1 - t) + bot_c[1] * t),
                int(top_c[2] * (1 - t) + bot_c[2] * t),
                255,
            ),
        )

    use_cjk = ui_lang == "zh" or _has_cjk(data.city) or _has_cjk(data.condition_text)
    font_city = _load_font(14 * scale, bold=True, cjk=use_cjk)
    font_chip = _load_font(10 * scale, bold=True, cjk=use_cjk)
    font_temp = _load_font(42 * scale, bold=True)
    font_cond = _load_font(13 * scale, bold=True, cjk=use_cjk)
    font_meta = _load_font(11 * scale, bold=False, cjk=use_cjk)
    font_small = _load_font(9 * scale, bold=True, cjk=use_cjk)

    # Статический HUD: город, AQI, температура, ветер/влажность, карточка радара
    def draw_static_hud(d: ImageDraw.ImageDraw) -> None:
        d.text((14 * scale, 10 * scale), data.city[:16], font=font_city, fill=(248, 250, 252, 255))

        # Бейдж AQI (или время обновления)
        if data.aqi is not None:
            aqi_col = (34, 197, 94) if data.aqi <= 40 else ((245, 158, 11) if data.aqi <= 80 else (239, 68, 68))
            chip = f"AQI {data.aqi}"
        else:
            aqi_col = (56, 189, 248)
            chip = data.updated_at
        cw = d.textbbox((0, 0), chip, font=font_chip)[2] + 14 * scale
        d.rounded_rectangle((w - cw - 12 * scale, 10 * scale, w - 12 * scale, 28 * scale), radius=7 * scale, fill=(*aqi_col, 48), outline=(*aqi_col, 160), width=scale)
        d.text((w - cw - 5 * scale, 12 * scale), chip, font=font_chip, fill=(*aqi_col, 255))

        # Крупная температура
        temp_val = int(round(data.temp_c))
        temp_str = f"{temp_val:+d}°" if temp_val > 0 else f"{temp_val}°"
        d.text((14 * scale, 34 * scale), temp_str, font=font_temp, fill=(255, 255, 255, 255))

        # Состояние погоды и ощущается/ветер/влажность
        d.text((14 * scale, 88 * scale), data.condition_text, font=font_cond, fill=(186, 230, 253, 255))
        feels = int(round(data.feels_like_c))
        meta_line = f"{tr(ui_lang, 'w_feels')} {feels}°  •  {data.wind_ms:.1f} {tr(ui_lang, 'w_wind')}  •  {data.humidity}%"
        d.text((14 * scale, 108 * scale), meta_line, font=font_meta, fill=(203, 213, 225, 235))

        # Нижняя карточка: радар осадков на 6 часов
        d.rounded_rectangle((10 * scale, 134 * scale, w - 10 * scale, h - 10 * scale), radius=12 * scale, fill=(8, 12, 22, 205), outline=(56, 189, 248, 110), width=scale)
        d.text((34 * scale, 142 * scale), tr(ui_lang, "w_radar"), font=font_small, fill=(125, 211, 252, 255))

        # 6 столбиков прогноза осадков
        probs = (data.next_hours_prob or [0] * 6)[:6]
        labels = (data.next_hours_labels or ["+1", "+2", "+3", "+4", "+5", "+6"])[:6]
        bar_w = 24 * scale
        gap = 10 * scale
        start_x = (w - (bar_w * 6 + gap * 5)) // 2
        y_base = 211 * scale
        max_h = 40 * scale

        for i in range(6):
            bx = start_x + i * (bar_w + gap)
            prob = max(0, min(100, int(probs[i])))
            bh = max(4 * scale, int(max_h * prob / 100))
            col = (56, 189, 248) if prob < 45 else ((59, 130, 246) if prob < 75 else (168, 85, 247))
            # Трек столбика
            d.rounded_rectangle((bx, y_base - max_h, bx + bar_w, y_base), radius=4 * scale, fill=(22, 32, 52, 220))
            # Заливка вероятности
            if prob > 0:
                d.rounded_rectangle((bx, y_base - bh, bx + bar_w, y_base), radius=4 * scale, fill=(*col, 240))
            # Процент сверху + час снизу
            p_txt = f"{prob}%"
            pw = d.textbbox((0, 0), p_txt, font=font_small)[2]
            d.text((bx + (bar_w - pw) // 2, y_base - max_h - 12 * scale), p_txt, font=font_small, fill=(203, 213, 225, 220))
            lw = d.textbbox((0, 0), labels[i], font=font_small)[2]
            d.text((bx + (bar_w - lw) // 2, y_base + 3 * scale), labels[i], font=font_small, fill=(148, 163, 184, 240))

    base = _alpha_layer(base, draw_static_hud)

    # Анимированный слой: облака / солнце / дождь / снег / молния + вращающийся луч мини-радара!
    frames: list[Image.Image] = []
    n_frames = 8
    durations = [135] * n_frames

    for fidx in range(n_frames):
        phase = fidx / n_frames
        def draw_anim(d: ImageDraw.ImageDraw, fi=fidx, ph=phase) -> None:
            # 1) Вращающийся мини-радар слева от заголовка «РАДАР ОСАДКОВ»
            rcx, rcy, rr = 22 * scale, 147 * scale, 7 * scale
            d.ellipse((rcx - rr, rcy - rr, rcx + rr, rcy + rr), fill=(12, 28, 38, 255), outline=(56, 189, 248, 220), width=scale)
            ang = ph * math.tau
            d.line((rcx, rcy, rcx + int(math.cos(ang) * (rr - 2)), rcy + int(math.sin(ang) * (rr - 2))), fill=(34, 197, 94, 255), width=2)
            d.ellipse((rcx - 2, rcy - 2, rcx + 2, rcy + 2), fill=(74, 222, 128, 255))

            # 2) Погодная анимация в правой верхней зоне (x: 135..230, y: 36..126)
            ox, oy = 184 * scale, 72 * scale
            drift = int(round(math.sin(ph * math.tau) * 6 * scale))

            if cat == "clear":
                if is_day:
                    # Пульсирующее солнце с лучами
                    sr = 22 * scale + int(round(math.sin(ph * math.tau) * 2 * scale))
                    d.ellipse((ox - sr - 10, oy - sr - 10, ox + sr + 10, oy + sr + 10), fill=(250, 204, 21, 55))
                    for k in range(8):
                        a = k * (math.tau / 8) + ph * (math.tau / 8)
                        x1 = ox + int(math.cos(a) * (sr + 6))
                        y1 = oy + int(math.sin(a) * (sr + 6))
                        x2 = ox + int(math.cos(a) * (sr + 18))
                        y2 = oy + int(math.sin(a) * (sr + 18))
                        d.line((x1, y1, x2, y2), fill=(253, 224, 71, 240), width=4)
                    d.ellipse((ox - sr, oy - sr, ox + sr, oy + sr), fill=(250, 204, 21, 255))
                else:
                    # Луна и мерцающие звёзды
                    d.ellipse((ox - 22 * scale, oy - 22 * scale, ox + 22 * scale, oy + 22 * scale), fill=(253, 224, 71, 255))
                    d.ellipse((ox - 8 * scale, oy - 26 * scale, ox + 28 * scale, oy + 14 * scale), fill=(10, 18, 46, 255))
                    for k, (sx, sy) in enumerate(((142, 48), (218, 46), (154, 100), (214, 98))):
                        r_st = (6 if (fi + k) % 2 == 0 else 3) * scale
                        _draw_sparkle(d, sx * scale, sy * scale, r_st, (254, 240, 138, 240))
            else:
                # Если переменная облачность днём — выглядывает солнце
                if cat == "partly_cloudy" and is_day:
                    d.ellipse((ox - 6 * scale, oy - 30 * scale, ox + 30 * scale, oy + 6 * scale), fill=(250, 204, 21, 255))
                # Объёмное облако
                cc = (148, 163, 184, 245) if cat in ("rain", "storm") else (226, 232, 240, 245)
                cc_hi = (100, 116, 139, 245) if cat in ("rain", "storm") else (248, 250, 252, 245)
                cx_cl = ox + drift
                d.ellipse((cx_cl - 34 * scale, oy - 12 * scale, cx_cl + 6 * scale, oy + 14 * scale), fill=cc)
                d.ellipse((cx_cl - 18 * scale, oy - 24 * scale, cx_cl + 24 * scale, oy + 10 * scale), fill=cc_hi)
                d.ellipse((cx_cl + 4 * scale, oy - 12 * scale, cx_cl + 36 * scale, oy + 14 * scale), fill=cc)

                # Дождь / Гроза
                if cat in ("rain", "storm"):
                    for k, rx in enumerate((154, 168, 182, 196, 210)):
                        dy = ((fi * 14 + k * 9) % 42) * scale
                        rx_s = rx * scale + drift // 2
                        ry_s = oy + 14 * scale + dy
                        d.line((rx_s, ry_s, rx_s - 5 * scale, ry_s + 12 * scale), fill=(56, 189, 248, 245), width=3)
                    if cat == "storm" and fi in (2, 6):
                        bolt = [
                            (ox + 2 * scale, oy + 10 * scale),
                            (ox - 10 * scale, oy + 28 * scale),
                            (ox + 2 * scale, oy + 28 * scale),
                            (ox - 6 * scale, oy + 50 * scale),
                            (ox + 16 * scale, oy + 22 * scale),
                            (ox + 4 * scale, oy + 22 * scale),
                        ]
                        d.polygon(bolt, fill=(253, 224, 71, 255))

                # Снег
                elif cat == "snow":
                    for k, sx in enumerate((148, 164, 180, 196, 212, 172)):
                        dy = ((fi * 10 + k * 11) % 44) * scale
                        sway = int(math.sin(ph * math.tau + k) * 5 * scale)
                        r_fl = (3 if k % 2 == 0 else 2) * scale
                        fx = sx * scale + sway
                        fy = oy + 14 * scale + dy
                        d.ellipse((fx - r_fl, fy - r_fl, fx + r_fl, fy + r_fl), fill=(241, 245, 249, 245))

        frame = _alpha_layer(base, draw_anim).convert("RGB").resize((SIZE, SIZE), Image.Resampling.LANCZOS)
        frames.append(frame)

    for colors in (64, 48):
        raw = _encode_gif(frames, durations, colors=colors, dither=Image.Dither.NONE)
        if len(raw) <= 65000:
            return raw
    return _encode_gif(frames[::2], [260] * 4, colors=48, dither=Image.Dither.NONE)
