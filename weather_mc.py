"""Minecraft Survival + HUD пиксельный рендерер погоды и радара осадков (240×240, 8 кадров GIF)."""

from __future__ import annotations

import io
import math
from PIL import Image, ImageDraw, ImageFont

from i18n import tr

SIZE = 240
P = 2  # Базовый размер одного пиксель-арт блока (120×120 логических пикселей -> 240×240)


def _load_font(size: int, bold: bool = False, cjk: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates: list[str] = []
    if cjk:
        candidates.extend([
            r"C:\Windows\Fonts\msyhbd.ttc" if bold else r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
        ])
    candidates.extend([
        r"C:\Windows\Fonts\consolab.ttf" if bold else r"C:\Windows\Fonts\consola.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf" if bold else r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ])
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _px(d: ImageDraw.ImageDraw, gx: int, gy: int, color: tuple, gw: int = 1, gh: int = 1) -> None:
    """Рисует чёткий пиксель-арт блок в координатах 120×120 (масштаб ×2)."""
    x0, y0 = gx * P, gy * P
    d.rectangle((x0, y0, x0 + gw * P - 1, y0 + gh * P - 1), fill=color)


def _draw_outlined_text(
    d: ImageDraw.ImageDraw,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple,
    outline: tuple = (10, 14, 28, 255),
    thick: int = 1,
    anchor: str | None = None,
) -> None:
    x, y = pos
    for ox in range(-thick, thick + 1):
        for oy in range(-thick, thick + 1):
            if ox == 0 and oy == 0:
                continue
            d.text((x + ox, y + oy), text, font=font, fill=outline, anchor=anchor)
    d.text((x, y), text, font=font, fill=fill, anchor=anchor)


def _choose_biome(category: str, temp_c: float) -> str:
    """Выбирает Minecraft-биом по погоде и температуре."""
    if category == "snow" or temp_c <= -2.0:
        return "snowy_taiga"
    if category == "storm":
        return "storm"
    if category in ("rain", "fog"):
        return "rainy_forest"
    if category == "cloudy":
        return "taiga"
    return "plains"


def _sky_palette(biome: str, is_day: bool) -> list[tuple[int, int, int]]:
    """Возвращает 6 полос пиксельного градиента неба (сверху вниз)."""
    if not is_day:
        if biome == "storm":
            return [(10, 8, 24), (16, 14, 38), (24, 22, 54), (30, 30, 68), (36, 38, 78), (42, 46, 86)]
        if biome == "snowy_taiga":
            return [(8, 16, 44), (12, 24, 62), (18, 36, 82), (26, 50, 102), (38, 66, 120), (54, 86, 138)]
        return [(8, 14, 38), (12, 22, 56), (18, 32, 74), (24, 44, 92), (32, 56, 108), (40, 68, 122)]

    # День
    if biome == "storm":
        return [(36, 44, 64), (48, 58, 80), (62, 74, 96), (76, 88, 110), (88, 100, 122), (98, 110, 132)]
    if biome in ("rainy_forest", "taiga"):
        return [(56, 78, 108), (74, 98, 128), (94, 118, 146), (114, 138, 164), (132, 154, 178), (148, 168, 190)]
    if biome == "snowy_taiga":
        return [(64, 110, 168), (86, 134, 190), (112, 158, 210), (140, 180, 224), (166, 200, 236), (192, 218, 244)]
    # Солнечные равнины (Plains)
    return [(42, 118, 222), (62, 142, 236), (88, 166, 244), (118, 188, 250), (148, 208, 252), (178, 224, 255)]


def _draw_spruce_tree(d: ImageDraw.ImageDraw, cx: int, base_y: int, h_tiers: int, snowy: bool, is_day: bool) -> None:
    """Ель из Minecraft (пиксельные ярусы + снежные шапки)."""
    trunk = (76, 52, 34, 255) if is_day else (46, 32, 22, 255)
    leaf_d = (20, 68, 46, 255) if is_day else (12, 42, 34, 255)
    leaf_m = (32, 92, 60, 255) if is_day else (18, 60, 46, 255)
    snow_c = (232, 244, 255, 255) if is_day else (188, 212, 240, 255)

    # Ствол
    _px(d, cx - 1, base_y - 4, trunk, 2, 5)
    y = base_y - 4
    for t in range(h_tiers):
        half_w = max(1, (h_tiers - t) + 1)
        _px(d, cx - half_w, y - 2, leaf_d, half_w * 2, 2)
        _px(d, cx - half_w + 1, y - 3, leaf_m, max(1, (half_w - 1) * 2), 2)
        if snowy:
            _px(d, cx - half_w + 1, y - 3, snow_c, max(1, half_w), 1)
        y -= 3
    _px(d, cx - 1, y - 2, snow_c if snowy else leaf_m, 2, 2)


def _draw_oak_tree(d: ImageDraw.ImageDraw, cx: int, base_y: int, is_day: bool) -> None:
    """Классический квадратный дуб из Minecraft."""
    trunk = (104, 72, 42, 255) if is_day else (58, 40, 24, 255)
    leaf_d = (38, 114, 38, 255) if is_day else (20, 62, 30, 255)
    leaf_m = (58, 152, 50, 255) if is_day else (30, 86, 40, 255)
    leaf_h = (88, 186, 68, 255) if is_day else (44, 110, 52, 255)

    _px(d, cx - 1, base_y - 7, trunk, 2, 8)
    _px(d, cx - 5, base_y - 13, leaf_d, 10, 6)
    _px(d, cx - 4, base_y - 15, leaf_m, 8, 5)
    _px(d, cx - 3, base_y - 15, leaf_h, 4, 2)
    _px(d, cx + 1, base_y - 12, leaf_h, 2, 2)


def _draw_mc_cabin(d: ImageDraw.ImageDraw, ox: int, base_y: int, biome: str, is_day: bool, frame_idx: int) -> None:
    """Уютный деревянный домик Minecraft с тёплыми окнами и анимированным дымом из трубы."""
    snowy = biome == "snowy_taiga"
    wall_d = (98, 62, 36, 255) if is_day else (64, 40, 24, 255)
    wall_m = (132, 86, 50, 255) if is_day else (88, 56, 34, 255)
    log_c = (72, 44, 24, 255) if is_day else (44, 28, 16, 255)
    roof_c = (86, 54, 34, 255) if is_day else (54, 36, 26, 255)
    snow_c = (238, 246, 255, 255) if is_day else (196, 218, 244, 255)
    stone_c = (118, 124, 134, 255) if is_day else (76, 84, 98, 255)

    # Тёплое мерцание окон (ночью/в снег/грозу светится особенно ярко)
    flicker = (frame_idx % 2 == 0)
    if not is_day or biome in ("snowy_taiga", "storm", "rainy_forest"):
        win_c = (255, 206, 76, 255) if flicker else (255, 184, 54, 255)
        win_hi = (255, 242, 168, 255)
    else:
        win_c = (116, 184, 232, 255)
        win_hi = (190, 232, 255, 255)

    # Стены домика (ширина 20, высота 11 логических px -> 40×22 реальных px)
    _px(d, ox + 2, base_y - 10, wall_m, 16, 10)
    # Горизонтальные брёвна
    for ry in range(base_y - 9, base_y, 2):
        _px(d, ox + 2, ry, wall_d, 16, 1)
    # Угловые столбы
    _px(d, ox + 2, base_y - 10, log_c, 2, 10)
    _px(d, ox + 16, base_y - 10, log_c, 2, 10)

    # Дверь и окна
    _px(d, ox + 9, base_y - 6, log_c, 3, 6)
    _px(d, ox + 10, base_y - 5, (150, 100, 56, 255), 1, 5)
    # Левое и правое окна
    for wx in (ox + 5, ox + 13):
        _px(d, wx, base_y - 6, log_c, 3, 3)
        _px(d, wx + 1, base_y - 5, win_c, 2, 2)
        _px(d, wx + 1, base_y - 5, win_hi, 1, 1)

    # Дымоход (справа на крыше)
    _px(d, ox + 14, base_y - 18, stone_c, 3, 6)
    _px(d, ox + 14, base_y - 18, (152, 160, 174, 255), 1, 5)

    # Треугольная ступенчатая крыша
    for step in range(6):
        rw = 20 - step * 2
        rx = ox + step
        ry = base_y - 10 - step
        _px(d, rx, ry, roof_c, rw, 1)
        if snowy:
            _px(d, rx, ry - 1, snow_c, rw, 1)
    # Чердачное окошко
    _px(d, ox + 9, base_y - 12, win_c, 2, 2)

    # Анимированный пиксельный дым из трубы (8 кадров)
    smoke_col = (210, 222, 238, 210) if is_day else (140, 158, 186, 185)
    for k in range(3):
        phase = (frame_idx + k * 3) % 8
        sx = ox + 15 + (phase // 3)
        sy = base_y - 19 - phase
        sw = 2 if phase < 5 else 1
        _px(d, sx, sy, smoke_col, sw, 1)


def _draw_voxel_ground(d: ImageDraw.ImageDraw, y_top: int, rows: int, biome: str, is_day: bool) -> None:
    """Рисует воксельные блоки земли/травы/снега Minecraft."""
    snowy = biome == "snowy_taiga"
    dirt_a = (116, 78, 48, 255) if is_day else (66, 44, 28, 255)
    dirt_b = (96, 62, 38, 255) if is_day else (52, 34, 22, 255)
    pebble = (138, 102, 72, 255) if is_day else (82, 58, 40, 255)
    grass_t = (92, 178, 62, 255) if is_day else (42, 98, 48, 255)
    grass_d = (66, 138, 44, 255) if is_day else (28, 72, 34, 255)
    snow_t = (240, 248, 255, 255) if is_day else (196, 220, 246, 255)
    snow_s = (196, 220, 244, 255) if is_day else (142, 172, 208, 255)

    for r in range(rows):
        gy = y_top + r
        for gx in range(0, 120, 2):
            if r == 0:
                col = snow_t if snowy else grass_t
            elif r == 1:
                if snowy:
                    col = snow_s if (gx // 2) % 3 == 0 else grass_d
                else:
                    col = grass_t if (gx // 2) % 2 == 0 else grass_d
            else:
                h = (gx * 7 + gy * 13) % 11
                col = pebble if h == 0 else (dirt_a if h % 2 == 0 else dirt_b)
            _px(d, gx, gy, col, 2, 1)


def _draw_pixel_cloud(d: ImageDraw.ImageDraw, gx: int, gy: int, dark: bool = False) -> None:
    """Объёмное пиксельное облако."""
    hi = (182, 194, 214, 255) if dark else (246, 250, 255, 255)
    mid = (138, 152, 176, 255) if dark else (214, 226, 244, 255)
    sh = (96, 110, 136, 255) if dark else (164, 184, 214, 255)
    # Тень снизу
    _px(d, gx + 1, gy + 6, sh, 16, 2)
    # Тело облака
    _px(d, gx, gy + 3, mid, 18, 3)
    _px(d, gx + 3, gy + 1, hi, 11, 3)
    _px(d, gx + 6, gy, hi, 6, 2)
    _px(d, gx + 1, gy + 3, hi, 15, 1)


def _draw_mini_icon(d: ImageDraw.ImageDraw, cx: int, cy: int, cat: str, is_day: bool = True) -> None:
    """Миниатюрный пиксель-арт спрайт погоды для слота хотбара Minecraft (в координатах 120×120)."""
    sun_c = (255, 214, 38, 255)
    sun_hi = (255, 246, 150, 255)
    cl_hi = (238, 244, 255, 255)
    cl_sh = (164, 182, 210, 255)

    if cat == "clear":
        if is_day:
            _px(d, cx - 2, cy - 2, sun_c, 5, 5)
            _px(d, cx - 1, cy - 1, sun_hi, 3, 3)
            _px(d, cx, cy - 4, sun_c, 1, 1)
            _px(d, cx, cy + 4, sun_c, 1, 1)
            _px(d, cx - 4, cy, sun_c, 1, 1)
            _px(d, cx + 4, cy, sun_c, 1, 1)
        else:
            _px(d, cx - 2, cy - 2, (250, 232, 130, 255), 4, 4)
            _px(d, cx, cy - 2, (26, 32, 52, 255), 2, 2)
    elif cat == "partly_cloudy":
        _px(d, cx - 3, cy - 3, sun_c, 4, 4)
        _px(d, cx - 2, cy, cl_hi, 6, 2)
        _px(d, cx - 3, cy + 1, cl_sh, 8, 2)
    else:
        dark = cat in ("rain", "storm")
        c1 = (180, 194, 216, 255) if dark else cl_hi
        c2 = (118, 132, 156, 255) if dark else cl_sh
        _px(d, cx - 2, cy - 3, c1, 5, 2)
        _px(d, cx - 4, cy - 1, c1, 8, 2)
        _px(d, cx - 3, cy + 1, c2, 6, 1)
        if cat == "snow":
            _px(d, cx - 2, cy + 3, (176, 228, 255, 255), 1, 1)
            _px(d, cx + 1, cy + 3, (238, 248, 255, 255), 1, 1)
        elif cat == "rain":
            _px(d, cx - 2, cy + 3, (56, 189, 248, 255), 1, 2)
            _px(d, cx + 1, cy + 3, (56, 189, 248, 255), 1, 2)
        elif cat == "storm":
            _px(d, cx, cy + 2, (253, 224, 71, 255), 2, 1)
            _px(d, cx - 1, cy + 3, (253, 224, 71, 255), 2, 1)
            _px(d, cx, cy + 4, (253, 224, 71, 255), 1, 1)


def _draw_heart(d: ImageDraw.ImageDraw, gx: int, gy: int, filled: bool) -> None:
    """Классическое пиксельное сердечко Minecraft (5×5 логических px)."""
    ol = (18, 12, 20, 255)
    red = (232, 38, 48, 255) if filled else (54, 48, 62, 255)
    hi = (255, 166, 172, 255) if filled else (74, 68, 84, 255)
    # Контур
    _px(d, gx, gy, ol, 2, 1)
    _px(d, gx + 3, gy, ol, 2, 1)
    _px(d, gx - 1, gy + 1, ol, 7, 2)
    _px(d, gx, gy + 3, ol, 5, 1)
    _px(d, gx + 1, gy + 4, ol, 3, 1)
    _px(d, gx + 2, gy + 5, ol, 1, 1)
    # Заливка
    _px(d, gx, gy + 1, red, 2, 2)
    _px(d, gx + 3, gy + 1, red, 2, 2)
    _px(d, gx + 2, gy + 2, red, 1, 2)
    _px(d, gx + 1, gy + 3, red, 3, 1)
    _px(d, gx + 2, gy + 4, red, 1, 1)
    # Блик
    _px(d, gx + 1, gy + 1, hi, 1, 1)


def _draw_armor(d: ImageDraw.ImageDraw, gx: int, gy: int, filled: bool) -> None:
    """Классическая иконка брони Minecraft (защита от холода/ветра)."""
    ol = (18, 22, 32, 255)
    col = (198, 214, 232, 255) if filled else (50, 56, 70, 255)
    hi = (242, 248, 255, 255) if filled else (70, 78, 94, 255)
    _px(d, gx, gy, ol, 5, 5)
    _px(d, gx + 1, gy + 1, col, 3, 3)
    _px(d, gx, gy + 1, col, 1, 2)
    _px(d, gx + 4, gy + 1, col, 1, 2)
    _px(d, gx + 1, gy + 1, hi, 1, 1)


def _draw_radar_minimap(
    d: ImageDraw.ImageDraw,
    x0: int,
    y0: int,
    size: int,
    probs: list[int],
    frame_idx: int,
    title: str,
    font_sm: ImageFont.ImageFont,
) -> None:
    """Радар осадков в стиле мини-карты Minecraft с 8-кадровым вращающимся лучом."""
    # Каменная рамка мини-карты
    d.rounded_rectangle((x0, y0, x0 + size, y0 + size + 12), radius=5, fill=(10, 18, 36, 225), outline=(74, 130, 190, 255), width=2)
    _draw_outlined_text(d, (x0 + size // 2, y0 + 2), title, font_sm, (214, 236, 255, 255), thick=1, anchor="ma")

    rx0, ry0 = x0 + 4, y0 + 13
    rsize = size - 8
    cx, cy = rx0 + rsize // 2, ry0 + rsize // 2
    rad = rsize // 2 - 2

    # Фон радара
    d.rectangle((rx0, ry0, rx0 + rsize, ry0 + rsize), fill=(6, 16, 34, 255))

    # Пиксельные облака осадков (из реальных вероятностей Open-Meteo)
    avg_prob = sum(probs) / max(1, len(probs))
    max_prob = max(probs) if probs else 0
    if max_prob >= 10:
        # Детерминированные кластеры ячеек осадков, масштаб и цвет зависят от вероятности
        cells = [
            (-16, -12, 0), (-12, -16, 0), (-18, -4, 1), (-12, -4, 1),
            (-10, 6, 2), (-14, 10, 2), (-6, 12, 3), (2, 14, 3),
            (8, 10, 4), (14, 4, 4), (10, -8, 5), (-4, 2, 1),
        ]
        for dx, dy, idx in cells:
            p = probs[idx % len(probs)]
            if p < 15:
                continue
            bx = cx + dx
            by = cy + dy
            if (bx - cx) ** 2 + (by - cy) ** 2 > (rad - 3) ** 2:
                continue
            if p >= 75:
                col = (146, 245, 76, 255)   # Сильные осадки (зелёно-жёлтый)
                sz = 6
            elif p >= 50:
                col = (36, 198, 255, 255)   # Средние (циан)
                sz = 6
            elif p >= 30:
                col = (34, 118, 242, 255)   # Умеренные (синий)
                sz = 5
            else:
                col = (26, 74, 178, 255)    # Слабые (тёмно-синий)
                sz = 4
            d.rectangle((bx - sz // 2, by - sz // 2, bx + sz // 2, by + sz // 2), fill=col)
            if p >= 80:
                d.rectangle((bx - 1, by - 1, bx + 2, by + 2), fill=(250, 224, 58, 255))

    # Сетка радара (кольца и перекрестие)
    grid_c = (28, 86, 134, 200)
    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), outline=(56, 178, 232, 235), width=1)
    d.ellipse((cx - rad * 2 // 3, cy - rad * 2 // 3, cx + rad * 2 // 3, cy + rad * 2 // 3), outline=grid_c, width=1)
    d.ellipse((cx - rad // 3, cy - rad // 3, cx + rad // 3, cy + rad // 3), outline=grid_c, width=1)
    d.line((cx - rad, cy, cx + rad, cy), fill=grid_c, width=1)
    d.line((cx, cy - rad, cx, cy + rad), fill=grid_c, width=1)

    # Вращающийся луч радара (8 кадров, полный оборот)
    ang = (frame_idx / 8.0) * math.tau - math.pi / 4.0
    # Хвост засветки за лучом
    for trail_i, alpha in ((1, 95), (2, 55)):
        ta = ang - trail_i * 0.24
        tx = cx + int(math.cos(ta) * rad)
        ty = cy + int(math.sin(ta) * rad)
        d.line((cx, cy, tx, ty), fill=(56, 228, 255, alpha), width=2)
    ex = cx + int(math.cos(ang) * rad)
    ey = cy + int(math.sin(ang) * rad)
    d.line((cx, cy, ex, ey), fill=(156, 248, 255, 255), width=2)
    d.ellipse((cx - 2, cy - 2, cx + 2, cy + 2), fill=(125, 242, 255, 255))

    # Процент вероятности в уголке радара
    if avg_prob > 0:
        d.text((rx0 + 2, ry0 + rsize - 10), f"{int(max_prob)}%", font=font_sm, fill=(148, 226, 255, 255))


def render_minecraft_weather_gif(data, ui_lang: str = "ru", encode_gif_fn=None) -> bytes:
    """Рендерит 8-кадровый анимированный GIF погоды в стиле Minecraft Survival + HUD (240×240)."""
    lg = ui_lang if ui_lang in ("ru", "en", "zh") else "ru"
    is_cjk = lg == "zh"
    biome = _choose_biome(data.category, data.temp_c)
    is_day = bool(data.is_day)

    f_city = _load_font(15, bold=True, cjk=is_cjk)
    f_temp = _load_font(44, bold=True, cjk=False)
    f_sub = _load_font(11, bold=True, cjk=is_cjk)
    f_stat = _load_font(11, bold=True, cjk=is_cjk)
    f_slot_h = _load_font(10, bold=True, cjk=False)
    f_slot_t = _load_font(11, bold=True, cjk=False)
    f_radar = _load_font(10, bold=True, cjk=is_cjk)
    f_xp = _load_font(9, bold=True, cjk=False)

    # Статичный слой мира (рисуем один раз на 240×240 RGBA)
    world = Image.new("RGBA", (SIZE, SIZE), (8, 14, 34, 255))
    wd = ImageDraw.Draw(world)

    # 1. Пиксельное небо (6 ступенчатых полос)
    sky_bands = _sky_palette(biome, is_day)
    band_h = 160 // len(sky_bands)
    for i, col in enumerate(sky_bands):
        wd.rectangle((0, i * band_h, SIZE, (i + 1) * band_h + 2), fill=(*col, 255))

    # 2. Квадратное Minecraft-солнце или луна (между температурой и радаром)
    if is_day and biome in ("plains", "snowy_taiga"):
        _px(d=wd, gx=62, gy=14, color=(255, 232, 118, 90), gw=10, gh=10)
        _px(d=wd, gx=64, gy=16, color=(255, 224, 68, 255), gw=6, gh=6)
        _px(d=wd, gx=65, gy=17, color=(255, 248, 178, 255), gw=4, gh=4)
    elif not is_day:
        _px(d=wd, gx=64, gy=15, color=(234, 242, 255, 255), gw=6, gh=6)
        _px(d=wd, gx=65, gy=16, color=(198, 212, 236, 255), gw=2, gh=2)
        _px(d=wd, gx=67, gy=18, color=(184, 198, 224, 255), gw=2, gh=2)

    # 3. Дальние силуэты гор/леса
    hill_c = (28, 48, 86, 255) if not is_day else (92, 128, 166, 255)
    if biome == "plains" and is_day:
        hill_c = (78, 146, 116, 255)
    hill_profile = [58, 56, 54, 52, 54, 56, 59, 61, 60, 58, 56, 55, 57, 60, 62, 60, 57, 55, 54, 56]
    for i, hy in enumerate(hill_profile):
        _px(wd, i * 6, hy, hill_c, 6, 82 - hy)

    # 4. Деревья биома (слева лес + справа за домиком)
    ground_y = 75  # логическая координата земли (y=150 px)
    if biome in ("snowy_taiga", "taiga", "storm"):
        snowy = (biome == "snowy_taiga")
        _draw_spruce_tree(wd, 7, ground_y, 7, snowy, is_day)
        _draw_spruce_tree(wd, 19, ground_y, 5, snowy, is_day)
        _draw_spruce_tree(wd, 31, ground_y, 6, snowy, is_day)
        _draw_spruce_tree(wd, 44, ground_y, 4, snowy, is_day)
        _draw_spruce_tree(wd, 82, ground_y, 5, snowy, is_day)
        _draw_spruce_tree(wd, 114, ground_y, 5, snowy, is_day)
    else:
        _draw_oak_tree(wd, 10, ground_y, is_day)
        _draw_oak_tree(wd, 26, ground_y, is_day)
        _draw_oak_tree(wd, 42, ground_y, is_day)
        _draw_oak_tree(wd, 84, ground_y, is_day)

    # 5. Воксельная земля (под домиком и внизу под хотбаром)
    _draw_voxel_ground(wd, ground_y, 12, biome, is_day)
    _draw_voxel_ground(wd, 116, 4, biome, is_day)

    # Цветочки в летнем биоме Plains
    if biome == "plains":
        for fx, fcol in ((16, (238, 68, 68, 255)), (35, (250, 224, 52, 255)), (76, (238, 68, 68, 255))):
            _px(wd, fx, ground_y - 1, fcol, 1, 1)

    # 6. Верхняя строка: пиксельная метка локации + Город + Язык/биом
    wd.rectangle((0, 0, SIZE, 24), fill=(8, 14, 30, 145))
    # Пиксельный пин локации
    _px(wd, 4, 3, (226, 240, 255, 255), 3, 4)
    _px(wd, 5, 4, (24, 38, 68, 255), 1, 1)
    _px(wd, 5, 7, (226, 240, 255, 255), 1, 2)
    city_txt = data.city[:13]
    _draw_outlined_text(wd, (20, 4), city_txt, f_city, (248, 252, 255, 255), thick=2)
    lang_badge = "RU" if lg == "ru" else ("EN" if lg == "en" else "中文")
    wd.rounded_rectangle((202, 4, 234, 20), radius=4, fill=(20, 32, 62, 220), outline=(92, 136, 198, 255), width=1)
    _draw_outlined_text(wd, (218, 6), lang_badge, f_radar, (226, 240, 255, 255), thick=1, anchor="ma")

    # Температура крупно с толстой пиксельной обводкой
    t_str = f"{data.temp_c:+.0f}°" if round(data.temp_c) != 0 else "0°"
    _draw_outlined_text(wd, (10, 28), t_str, f_temp, (255, 255, 255, 255), outline=(10, 16, 32, 255), thick=2)

    # «Ощущается как»
    feels_str = f"{tr(lg, 'w_feels')} {data.feels_like_c:+.0f}°"
    _draw_outlined_text(wd, (12, 82), feels_str, f_sub, (206, 228, 252, 255), outline=(10, 16, 32, 255), thick=1)

    # 7. Компактная плашка статов (ветер | влажность | AQI) слева от домика
    wd.rounded_rectangle((6, 120, 174, 144), radius=4, fill=(10, 16, 32, 215), outline=(64, 98, 148, 255), width=1)
    # Иконка ветра (пиксельная)
    _px(wd, 6, 64, (86, 198, 255, 255), 4, 1)
    _px(wd, 5, 66, (86, 198, 255, 255), 5, 1)
    _px(wd, 6, 68, (56, 168, 232, 255), 3, 1)
    _draw_outlined_text(wd, (24, 125), f"{data.wind_ms:.1f}", f_stat, (242, 248, 255, 255), thick=1)

    # Иконка капли (влажность)
    _px(wd, 32, 64, (56, 189, 248, 255), 1, 1)
    _px(wd, 31, 65, (56, 189, 248, 255), 3, 3)
    _px(wd, 32, 66, (166, 232, 255, 255), 1, 1)
    _draw_outlined_text(wd, (72, 125), f"{data.humidity}%", f_stat, (242, 248, 255, 255), thick=1)

    # AQI (качество воздуха)
    aqi_val = data.aqi if data.aqi is not None else 25
    if aqi_val <= 40:
        aqi_c = (74, 222, 128, 255)
    elif aqi_val <= 70:
        aqi_c = (250, 204, 21, 255)
    else:
        aqi_c = (248, 113, 113, 255)
    # Иконка листочка
    _px(wd, 56, 64, aqi_c, 3, 2)
    _px(wd, 55, 66, aqi_c, 3, 2)
    _draw_outlined_text(wd, (122, 125), f"AQI {aqi_val}", f_stat, aqi_c, thick=1)

    # 8. Minecraft Survival HUD: Сердечки (AQI) + Броня (комфорт) + XP-полоска (влажность)
    # 5 сердечек здоровья воздуха
    hearts_full = 5 if aqi_val <= 30 else (4 if aqi_val <= 50 else (3 if aqi_val <= 75 else (2 if aqi_val <= 100 else 1)))
    for i in range(5):
        _draw_heart(wd, 5 + i * 8, 74, filled=(i < hearts_full))

    # 5 иконок брони (комфорт по ощущаемой температуре и ветру)
    comfort_pen = max(0.0, abs(data.feels_like_c - 18.0) / 8.0) + data.wind_ms / 6.0
    armor_full = max(1, min(5, int(round(5.4 - comfort_pen * 0.7))))
    for i in range(5):
        _draw_armor(wd, 76 + i * 8, 74, filled=(i < armor_full))

    # Зелёная Minecraft XP-шкала (влажность 0..100%)
    xp_x0, xp_y0, xp_w, xp_h = 8, 163, 224, 7
    wd.rectangle((xp_x0, xp_y0, xp_x0 + xp_w, xp_y0 + xp_h), fill=(18, 24, 22, 255), outline=(10, 14, 16, 255), width=1)
    fill_w = max(2, int((xp_w - 2) * max(0, min(100, data.humidity)) / 100))
    wd.rectangle((xp_x0 + 1, xp_y0 + 1, xp_x0 + 1 + fill_w, xp_y0 + xp_h - 1), fill=(116, 232, 62, 255))
    wd.rectangle((xp_x0 + 1, xp_y0 + 1, xp_x0 + 1 + fill_w, xp_y0 + 2), fill=(176, 255, 118, 255))
    # Деления на XP-шкале
    for seg in range(1, 10):
        sx = xp_x0 + int(xp_w * seg / 10)
        wd.line((sx, xp_y0 + 1, sx, xp_y0 + xp_h - 1), fill=(16, 30, 18, 200), width=1)
    # Уровень по центру XP-шкалы (текущая температура)
    _draw_outlined_text(wd, (SIZE // 2, xp_y0 - 4), f"{data.humidity}%", f_xp, (132, 255, 76, 255), thick=1, anchor="ma")

    # 9. Нижний 6-слотовый Хотбар Minecraft = Прогноз на 6 часов
    hb_x0, hb_y0 = 6, 174
    slot_w, slot_h, gap = 36, 56, 2
    labels = (data.next_hours_labels or ["06", "07", "08", "09", "10", "11"])[:6]
    probs = (data.next_hours_prob or [0] * 6)[:6]
    temps = (data.next_hours_temp or [data.temp_c] * 6)[:6]
    cats = (data.next_hours_cats or [data.category] * 6)[:6]

    for i in range(6):
        sx = hb_x0 + i * (slot_w + gap)
        sy = hb_y0
        is_sel = (i == 0)
        # Аутентичная 3D-рамка слота инвентаря Minecraft
        border_outer = (232, 240, 255, 255) if is_sel else (22, 28, 42, 255)
        border_inner = (138, 152, 178, 255) if is_sel else (86, 98, 124, 255)
        bg_slot = (26, 36, 62, 242) if is_sel else (18, 26, 46, 238)
        wd.rectangle((sx, sy, sx + slot_w, sy + slot_h), fill=bg_slot, outline=border_outer, width=2 if is_sel else 1)
        wd.rectangle((sx + 2, sy + 2, sx + slot_w - 2, sy + slot_h - 2), outline=border_inner, width=1)

        # Час
        hr = labels[i] if i < len(labels) else f"+{i+1}"
        _draw_outlined_text(wd, (sx + slot_w // 2, sy + 4), hr, f_slot_h, (186, 208, 238, 255), thick=1, anchor="ma")

        # Мини-иконка погоды (в логических координатах 120×120)
        cat_i = cats[i] if i < len(cats) else data.category
        _draw_mini_icon(wd, (sx + slot_w // 2) // P, (sy + 26) // P, cat_i, is_day=is_day)

        # Почасовая температура
        ti = temps[i] if i < len(temps) else data.temp_c
        t_lbl = f"{ti:+.0f}°" if round(ti) != 0 else "0°"
        _draw_outlined_text(wd, (sx + slot_w // 2, sy + 39), t_lbl, f_slot_t, (248, 252, 255, 255), thick=1, anchor="ma")

        # Тонкая полоска вероятности осадков внизу слота
        pr = probs[i] if i < len(probs) else 0
        if pr >= 15:
            bar_c = (182, 108, 255, 255) if pr >= 70 else ((56, 189, 248, 255) if pr >= 40 else (72, 132, 224, 255))
            bw = max(4, int((slot_w - 6) * min(100, pr) / 100))
            wd.rectangle((sx + 3, sy + slot_h - 5, sx + 3 + bw, sy + slot_h - 3), fill=bar_c)

    # 10. Генерируем 8 кадров анимации (домик с дымом, облако, снег/дождь/молния, радар, звёзды)
    radar_title = "РАДАР" if lg == "ru" else ("RADAR" if lg == "en" else "雷达")
    frames: list[Image.Image] = []
    durations = [160] * 8

    # Позиции звёзд и снежинок
    stars = [(14, 16), (34, 12), (46, 22), (68, 14), (74, 28), (22, 46), (62, 40)]
    flakes = [
        (8, 20), (24, 34), (42, 18), (58, 28), (72, 16), (16, 52),
        (36, 48), (52, 56), (66, 44), (80, 52), (12, 66), (48, 64),
        (60, 36), (28, 24), (76, 38), (92, 58),
    ]

    for fi in range(8):
        fr = world.copy()
        fd = ImageDraw.Draw(fr)

        # Мерцающие звёзды ночью
        if not is_day:
            for k, (sx, sy) in enumerate(stars):
                col_st = (255, 252, 210, 255) if (fi + k) % 2 == 0 else (126, 152, 204, 220)
                _px(fd, sx, sy, col_st, 1, 1)

        # Домик Minecraft с мерцающими окнами и поднимающимся дымом
        _draw_mc_cabin(fd, ox=92, base_y=ground_y, biome=biome, is_day=is_day, frame_idx=fi)

        # Плавающее пиксельное облако рядом с температурой
        drift = int(round(math.sin(fi / 8.0 * math.tau) * 1.5))
        if biome != "plains" or data.category != "clear":
            _draw_pixel_cloud(fd, gx=55 + drift, gy=28, dark=(biome in ("storm", "rainy_forest")))

        # Частицы погоды (8 кадров)
        if biome == "snowy_taiga" or data.category == "snow":
            for k, (fx0, fy0) in enumerate(flakes):
                fy = (fy0 + fi * 6 + k * 3) % 66 + 12
                fx = (fx0 + int(math.sin((fi + k) * 0.8) * 2)) % 116
                # Не перекрываем радар справа вверху
                if fx >= 76 and fy <= 56:
                    continue
                fl_c = (244, 250, 255, 255) if k % 2 == 0 else (186, 224, 255, 255)
                if k % 4 == 0:
                    # Снежинка крестиком '+'
                    _px(fd, fx, fy, fl_c, 1, 1)
                    _px(fd, fx - 1, fy, fl_c, 3, 1)
                    _px(fd, fx, fy - 1, fl_c, 1, 3)
                else:
                    _px(fd, fx, fy, fl_c, 1, 1)
        elif biome in ("rainy_forest", "storm") or data.category in ("rain", "storm"):
            for k, (rx0, ry0) in enumerate(flakes):
                ry = (ry0 + fi * 9 + k * 4) % 64 + 14
                rx = (rx0 - fi * 2) % 114
                if rx >= 76 and ry <= 56:
                    continue
                fd.line((rx * P, ry * P, (rx - 1) * P, (ry + 3) * P), fill=(86, 206, 255, 235), width=2)
            # Молния в грозу
            if biome == "storm" and fi in (2, 6):
                bolt = [(126, 72), (118, 92), (126, 92), (120, 114), (136, 86), (128, 86)]
                fd.polygon(bolt, fill=(255, 238, 88, 255))

        # Радар-миникарта справа вверху
        _draw_radar_minimap(fd, x0=156, y0=27, size=78, probs=probs, frame_idx=fi, title=radar_title, font_sm=f_radar)

        frames.append(fr.convert("RGB"))

    if encode_gif_fn is not None:
        for colors in (96, 64):
            raw = encode_gif_fn(frames, durations, colors=colors, dither=Image.Dither.NONE)
            if len(raw) <= 95000:
                return raw
        return encode_gif_fn(frames, durations, colors=64, dither=Image.Dither.NONE)

    buf = io.BytesIO()
    pal = [f.convert("P", palette=Image.Palette.ADAPTIVE, colors=64, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(buf, format="GIF", save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True)
    return buf.getvalue()
