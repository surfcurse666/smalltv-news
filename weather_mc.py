"""Minecraft Survival + HUD рендерер v3:
- 6 живых анимированных биомов (снежная тайга, равнины, пустыня, осенний лес, болото, гроза)
- Пиксельный шрифт для цифр, инфографика (ветер/влажность/AQI) в правом верхнем углу, шкала светового дня
- Отдельный полноэкранный радар осадков с реальной картой города (ESRI Dark Gray + RainViewer / органические фронты, без крутящегося луча)
"""

from __future__ import annotations

import io
import math
import logging
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
import requests

from i18n import tr

logger = logging.getLogger("smalltv.weather_mc")

SIZE = 240
P = 2  # 120×120 логических пикселей -> 240×240

_MAP_TILE_CACHE: dict[tuple[int, int, int], Image.Image] = {}

# -------------------- Истинный пиксельный шрифт 5×7 --------------------

PIXEL_GLYPHS: dict[str, list[str]] = {
    "0": ["01110", "10001", "10011", "10101", "11001", "10001", "01110"],
    "1": ["00100", "01100", "00100", "00100", "00100", "00100", "01110"],
    "2": ["01110", "10001", "00001", "00110", "01000", "10000", "11111"],
    "3": ["01110", "10001", "00001", "00110", "00001", "10001", "01110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "5": ["11111", "10000", "11110", "00001", "00001", "10001", "01110"],
    "6": ["00110", "01000", "10000", "11110", "10001", "10001", "01110"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    "8": ["01110", "10001", "10001", "01110", "10001", "10001", "01110"],
    "9": ["01110", "10001", "10001", "01111", "00001", "00010", "01100"],
    "+": ["00000", "00100", "00100", "11111", "00100", "00100", "00000"],
    "-": ["00000", "00000", "00000", "11111", "00000", "00000", "00000"],
    "°": ["01100", "10010", "10010", "01100", "00000", "00000", "00000"],
    "%": ["11001", "11010", "00100", "01000", "10110", "00110", "00000"],
    ".": ["00000", "00000", "00000", "00000", "00000", "01100", "01100"],
    ":": ["00000", "00100", "00100", "00000", "00100", "00100", "00000"],
    " ": ["000", "000", "000", "000", "000", "000", "000"],
}


def _pixel_text_width(text: str, scale: int) -> int:
    w = 0
    for ch in text:
        g = PIXEL_GLYPHS.get(ch, PIXEL_GLYPHS[" "])
        w += (len(g[0]) + 1) * scale
    return max(0, w - scale)


def _draw_pixel_text(
    d: ImageDraw.ImageDraw,
    x: int,
    y: int,
    text: str,
    scale: int = 2,
    fill: tuple = (255, 255, 255, 255),
    outline: tuple | None = (8, 12, 24, 255),
    align: str = "left",
) -> None:
    tw = _pixel_text_width(text, scale)
    if align == "center":
        x -= tw // 2
    elif align == "right":
        x -= tw

    if outline is not None:
        cx = x
        ot = max(1, scale // 2)
        for ch in text:
            g = PIXEL_GLYPHS.get(ch, PIXEL_GLYPHS[" "])
            for ry, row in enumerate(g):
                for rx, bit in enumerate(row):
                    if bit == "1":
                        px0, py0 = cx + rx * scale, y + ry * scale
                        d.rectangle((px0 - ot, py0 - ot, px0 + scale - 1 + ot, py0 + scale - 1 + ot), fill=outline)
            cx += (len(g[0]) + 1) * scale

    cx = x
    for ch in text:
        g = PIXEL_GLYPHS.get(ch, PIXEL_GLYPHS[" "])
        for ry, row in enumerate(g):
            for rx, bit in enumerate(row):
                if bit == "1":
                    px0, py0 = cx + rx * scale, y + ry * scale
                    d.rectangle((px0, py0, px0 + scale - 1, py0 + scale - 1), fill=fill)
        cx += (len(g[0]) + 1) * scale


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
    ])
    for p in candidates:
        try:
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _px(d: ImageDraw.ImageDraw, gx: int, gy: int, color: tuple, gw: int = 1, gh: int = 1) -> None:
    x0, y0 = gx * P, gy * P
    d.rectangle((x0, y0, x0 + gw * P - 1, y0 + gh * P - 1), fill=color)


def _text_out(
    d: ImageDraw.ImageDraw,
    pos: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple,
    outline: tuple = (8, 12, 24, 255),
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
    """Выбирает один из 6 богатых Minecraft-биомов по погоде и температуре."""
    if category == "storm":
        return "storm"
    if category == "snow" or temp_c <= -1.5:
        return "snowy_taiga"
    if category in ("rain", "fog"):
        return "swamp"
    if temp_c >= 29.0 and category in ("clear", "partly_cloudy"):
        return "desert"
    if temp_c <= 12.0 or category == "cloudy":
        return "autumn"
    return "plains"


def _sky_palette(biome: str, is_day: bool) -> list[tuple[int, int, int]]:
    if not is_day:
        if biome == "storm":
            return [(10, 8, 26), (16, 14, 42), (24, 22, 58), (32, 30, 74), (40, 38, 86), (48, 46, 94)]
        return [(8, 14, 40), (12, 22, 58), (18, 34, 80), (26, 48, 100), (36, 64, 118), (48, 80, 134)]
    if biome == "desert":
        return [(56, 134, 226), (92, 162, 236), (138, 192, 244), (186, 214, 238), (228, 224, 206), (244, 226, 184)]
    if biome == "autumn":
        return [(68, 108, 162), (96, 134, 184), (132, 160, 202), (168, 182, 208), (202, 194, 198), (224, 200, 184)]
    if biome == "swamp":
        return [(42, 62, 82), (56, 78, 98), (72, 94, 112), (88, 110, 126), (104, 124, 138), (118, 136, 148)]
    if biome == "snowy_taiga":
        return [(62, 108, 168), (84, 132, 190), (110, 156, 210), (138, 178, 224), (166, 198, 236), (192, 216, 244)]
    return [(38, 114, 224), (60, 140, 238), (88, 166, 246), (118, 190, 250), (148, 210, 254), (178, 226, 255)]


def _draw_spruce(d, cx, by, tiers, snowy, is_day, sway=0):
    trunk = (76, 52, 34, 255) if is_day else (46, 32, 22, 255)
    ld = (20, 72, 48, 255) if is_day else (12, 46, 36, 255)
    lm = (32, 98, 64, 255) if is_day else (18, 66, 50, 255)
    sn = (236, 246, 255, 255) if is_day else (196, 220, 248, 255)
    _px(d, cx - 1, by - 4, trunk, 2, 5)
    y = by - 4
    for t in range(tiers):
        hw = max(1, (tiers - t) + 1)
        dx = sway if t >= tiers - 2 else 0
        _px(d, cx - hw + dx, y - 2, ld, hw * 2, 2)
        _px(d, cx - hw + 1 + dx, y - 3, lm, max(1, (hw - 1) * 2), 2)
        if snowy:
            _px(d, cx - hw + 1 + dx, y - 3, sn, max(1, hw), 1)
        y -= 3
    _px(d, cx - 1 + sway, y - 2, sn if snowy else lm, 2, 2)


def _draw_oak(d, cx, by, is_day, palette="green"):
    if palette == "autumn_orange":
        trunk, ld, lm, lh = (224, 220, 214, 255), (176, 74, 24, 255), (218, 112, 34, 255), (246, 164, 54, 255)
    elif palette == "autumn_gold":
        trunk, ld, lm, lh = (224, 220, 214, 255), (186, 134, 22, 255), (232, 178, 36, 255), (252, 216, 78, 255)
    elif palette == "swamp":
        trunk, ld, lm, lh = (66, 48, 34, 255), (34, 68, 42, 255), (48, 92, 52, 255), (66, 114, 62, 255)
    else:
        trunk = (104, 72, 42, 255) if is_day else (58, 40, 24, 255)
        ld = (38, 114, 38, 255) if is_day else (20, 62, 30, 255)
        lm = (58, 154, 50, 255) if is_day else (30, 86, 40, 255)
        lh = (92, 192, 70, 255) if is_day else (44, 110, 52, 255)

    _px(d, cx - 1, by - 8, trunk, 2, 9)
    if palette.startswith("autumn"):
        _px(d, cx - 1, by - 6, (44, 44, 50, 255), 1, 1)
        _px(d, cx, by - 3, (44, 44, 50, 255), 1, 1)
    _px(d, cx - 5, by - 14, ld, 10, 6)
    _px(d, cx - 4, by - 16, lm, 8, 5)
    _px(d, cx - 3, by - 16, lh, 4, 2)
    if palette == "swamp":
        _px(d, cx - 5, by - 8, (46, 98, 54, 255), 1, 5)
        _px(d, cx + 4, by - 8, (46, 98, 54, 255), 1, 6)


def _draw_cactus(d, cx, by, h=11):
    c1, c2, c3 = (46, 128, 44, 255), (66, 158, 56, 255), (28, 92, 32, 255)
    _px(d, cx - 1, by - h, c1, 3, h)
    _px(d, cx, by - h, c2, 1, h)
    _px(d, cx - 4, by - h + 3, c1, 3, 2)
    _px(d, cx - 4, by - h + 1, c2, 2, 3)
    _px(d, cx + 2, by - h + 5, c1, 3, 2)
    _px(d, cx + 3, by - h + 2, c3, 2, 4)
    _px(d, cx, by - h - 1, (248, 104, 156, 255), 1, 1)


def _draw_cabin(d, ox, by, biome, is_day, fi):
    snowy = biome == "snowy_taiga"
    if biome == "desert":
        s1, s2, s3 = (218, 196, 146, 255), (194, 170, 120, 255), (236, 218, 170, 255)
        ter = (196, 94, 52, 255)
        _px(d, ox + 2, by - 12, s1, 16, 12)
        _px(d, ox + 2, by - 13, s3, 16, 2)
        _px(d, ox + 2, by - 10, ter, 16, 1)
        for rx in range(ox + 2, ox + 18, 3):
            _px(d, rx, by - 14, s2, 2, 1)
        _px(d, ox + 8, by - 7, (76, 52, 32, 255), 4, 7)
        _px(d, ox + 4, by - 7, (44, 56, 78, 255), 2, 3)
        _px(d, ox + 14, by - 7, (44, 56, 78, 255), 2, 3)
        return

    wall_d = (102, 66, 38, 255) if is_day else (72, 46, 28, 255)
    wall_m = (138, 92, 54, 255) if is_day else (98, 64, 38, 255)
    log_c = (72, 44, 24, 255) if is_day else (46, 30, 18, 255)
    roof_c = (86, 54, 34, 255) if is_day else (58, 38, 26, 255)
    snow_c = (240, 248, 255, 255) if is_day else (204, 226, 248, 255)
    stone_c = (118, 124, 134, 255) if is_day else (78, 86, 102, 255)

    flick = fi in (0, 2, 3, 5, 7)
    warm = (not is_day) or biome in ("snowy_taiga", "storm", "swamp")
    win_c = ((255, 210, 78, 255) if flick else (255, 176, 46, 255)) if warm else (122, 190, 238, 255)
    win_hi = (255, 246, 182, 255) if warm else (198, 236, 255, 255)

    _px(d, ox + 2, by - 10, wall_m, 16, 10)
    for ry in range(by - 9, by, 2):
        _px(d, ox + 2, ry, wall_d, 16, 1)
    _px(d, ox + 2, by - 10, log_c, 2, 10)
    _px(d, ox + 16, by - 10, log_c, 2, 10)
    _px(d, ox + 9, by - 6, log_c, 3, 6)
    _px(d, ox + 10, by - 5, (154, 104, 58, 255), 1, 5)
    for wx in (ox + 5, ox + 13):
        _px(d, wx, by - 6, log_c, 3, 3)
        _px(d, wx + 1, by - 5, win_c, 2, 2)
        _px(d, wx + 1, by - 5, win_hi, 1, 1)

    if warm:
        # Живой факел у двери + искорка вверх
        _px(d, ox + 8, by - 4, (112, 76, 42, 255), 1, 2)
        _px(d, ox + 8, by - 5, (255, 212, 56, 255) if flick else (255, 132, 34, 255), 1, 1)
        if fi in (1, 4, 6):
            _px(d, ox + 8 + (1 if fi == 4 else 0), by - 7 - (fi % 2), (255, 182, 68, 220), 1, 1)

    _px(d, ox + 14, by - 18, stone_c, 3, 6)
    for step in range(6):
        rw = 20 - step * 2
        _px(d, ox + step, by - 10 - step, roof_c, rw, 1)
        if snowy:
            _px(d, ox + step, by - 11 - step, snow_c, rw, 1)
    _px(d, ox + 9, by - 12, win_c, 2, 2)

    # Непрерывно вьющийся вверх дым из трубы
    smoke_c = (212, 226, 242, 210) if is_day else (154, 174, 206, 195)
    for k in range(3):
        ph = (fi + k * 3) % 8
        sx = ox + 15 + int(math.sin(ph * 0.9) * 1.3) + (ph // 4)
        _px(d, sx, by - 19 - ph, smoke_c, 2 if ph < 5 else 1, 1)


def _draw_ground(d, y_top, rows, biome, is_day):
    if biome == "desert":
        s1, s2, s3 = (232, 210, 152, 255), (214, 188, 130, 255), (194, 166, 112, 255)
        for r in range(rows):
            for gx in range(0, 120, 2):
                h = (gx * 5 + (y_top + r) * 11) % 7
                col = s1 if r == 0 else (s2 if h % 2 == 0 else s3)
                _px(d, gx, y_top + r, col, 2, 1)
        return

    snowy = biome == "snowy_taiga"
    dirt_a = (116, 78, 48, 255) if is_day else (66, 44, 28, 255)
    dirt_b = (96, 62, 38, 255) if is_day else (52, 34, 22, 255)
    pebble = (138, 102, 72, 255) if is_day else (82, 58, 40, 255)
    if biome == "autumn":
        gt, gd = (168, 134, 46, 255), (128, 96, 36, 255)
    elif biome == "swamp":
        gt, gd = (58, 104, 56, 255), (42, 76, 42, 255)
    else:
        gt = (94, 182, 64, 255) if is_day else (44, 104, 50, 255)
        gd = (68, 142, 46, 255) if is_day else (30, 74, 36, 255)
    sn_t = (242, 248, 255, 255) if is_day else (200, 224, 248, 255)
    sn_s = (196, 220, 244, 255) if is_day else (142, 172, 208, 255)

    for r in range(rows):
        gy = y_top + r
        for gx in range(0, 120, 2):
            if biome == "swamp" and r == 0 and 46 <= gx <= 76:
                _px(d, gx, gy, (42, 118, 142, 255), 2, 1)
                continue
            if r == 0:
                col = sn_t if snowy else gt
            elif r == 1:
                col = (sn_s if (gx // 2) % 3 == 0 else gd) if snowy else (gt if (gx // 2) % 2 == 0 else gd)
            else:
                h = (gx * 7 + gy * 13) % 11
                col = pebble if h == 0 else (dirt_a if h % 2 == 0 else dirt_b)
            _px(d, gx, gy, col, 2, 1)


def _draw_mob_lifelike(d, biome, is_day, gy, fi):
    """Индивидуальные живые анимации для каждого биома (без синхронного качания влево-вправо!)."""
    if biome == "snowy_taiga":
        # 1) Скелет стоит на страже, поворачивает голову и натягивает лук на кадрах 3..5!
        gx = 76
        ol, bn, bow = (16, 18, 28, 255), (232, 236, 242, 255), (146, 98, 52, 255)
        breath = -1 if fi in (4, 5) else 0
        _px(d, gx - 2, gy - 8 + breath, ol, 6, 4)
        _px(d, gx - 1, gy - 7 + breath, bn, 4, 3)
        # Глаза смотрят влево на кадрах 2..6
        look = -1 if fi in (2, 3, 4, 5) else 0
        _px(d, gx - 1 + look, gy - 6 + breath, ol, 1, 1)
        _px(d, gx + 2 + look, gy - 6 + breath, ol, 1, 1)
        _px(d, gx - 1, gy - 4, bn, 4, 2)
        _px(d, gx - 1, gy - 2, bn, 1, 2)
        _px(d, gx + 2, gy - 2, bn, 1, 2)
        if fi in (3, 4, 5):
            # Поднятый лук!
            _px(d, gx - 4, gy - 6, bow, 1, 4)
            _px(d, gx - 3, gy - 4, bn, 2, 1)
        # 2) Летучая мышь пикирует по восьмёрке и машет крыльями (3 фазы крыльев!)
        bat_path = [(52, -16), (56, -19), (62, -18), (66, -14), (62, -11), (57, -13), (52, -12), (49, -14)]
        bx, bdy = bat_path[fi]
        by = gy + bdy
        _px(d, bx, by, (44, 38, 56, 255), 3, 2)
        _px(d, bx, by, (248, 92, 92, 255), 1, 1)
        _px(d, bx + 2, by, (248, 92, 92, 255), 1, 1)
        wphase = fi % 3
        wy = by - 2 if wphase == 0 else (by if wphase == 1 else by + 1)
        _px(d, bx - 2, wy, (28, 24, 38, 255), 2, 1)
        _px(d, bx + 3, wy, (28, 24, 38, 255), 2, 1)

    elif biome == "plains":
        # 1) Овечка останавливается, наклоняет голову и щиплет травку на кадрах 3..6!
        gx = 58
        grazing = fi in (3, 4, 5, 6)
        chew = 1 if fi in (4, 6) else 0
        _px(d, gx - 3, gy - 5, (246, 248, 252, 255), 6, 4)
        _px(d, gx - 3, gy - 2, (214, 222, 234, 255), 6, 1)
        head_y = (gy - 3 + chew) if grazing else (gy - 6)
        _px(d, gx + 2, head_y, (224, 186, 160, 255), 3, 3)
        _px(d, gx + 4, head_y + 1, (24, 24, 30, 255), 1, 1)
        _px(d, gx - 2, gy - 1, (84, 68, 58, 255), 1, 2)
        _px(d, gx + 1, gy - 1, (84, 68, 58, 255), 1, 2)
        # 2) Пчела летит по плавной петле вокруг цветков!
        bee_path = [(34, -8), (38, -11), (43, -12), (47, -9), (44, -6), (40, -8), (36, -6), (33, -7)]
        bx, bdy = bee_path[fi]
        by = gy + bdy
        _px(d, bx, by, (250, 210, 44, 255), 4, 2)
        _px(d, bx + 1, by, (46, 36, 28, 255), 1, 2)
        _px(d, bx + 3, by, (46, 36, 28, 255), 1, 2)
        _px(d, bx + 1, by - (2 if fi % 2 == 0 else 1), (226, 244, 255, 240), 2, 1)

    elif biome == "autumn":
        # Рыжая лисичка сидит, виляет пушистым хвостом и подпрыгивает в охотничьей стойке!
        gx = 63
        pounce = -2 if fi in (5, 6) else 0
        tail_up = -1 if fi in (1, 2, 5, 6) else 0
        fox, white, dark = (228, 114, 34, 255), (248, 244, 238, 255), (38, 28, 24, 255)
        _px(d, gx - 3, gy - 4 + pounce, fox, 6, 3)
        _px(d, gx - 5, gy - 4 + pounce + tail_up, fox, 2, 2)
        _px(d, gx - 6, gy - 4 + pounce + tail_up, white, 1, 2)
        _px(d, gx + 2, gy - 5 + pounce, fox, 3, 3)
        _px(d, gx + 4, gy - 4 + pounce, white, 1, 1)
        _px(d, gx + 3, gy - 6 + pounce, dark, 1, 1)
        _px(d, gx - 2, gy - 1 + pounce, dark, 1, 2)
        _px(d, gx + 2, gy - 1 + pounce, dark, 1, 2)

    elif biome == "desert":
        # Пустынный кролик сидит спокойно (кадры 0..2), затем делает настоящий параболический прыжок!
        jump_arc = [(56, 0), (56, 0), (56, 0), (58, -3), (61, -5), (64, -3), (65, 0), (61, 0)]
        gx, jdy = jump_arc[fi]
        ry = gy + jdy
        fur, ear = (222, 198, 152, 255), (196, 168, 122, 255)
        _px(d, gx - 2, ry - 4, fur, 4, 3)
        _px(d, gx + 1, ry - 6 - (1 if fi == 1 else 0), ear, 1, 2)
        _px(d, gx + 2, ry - 5, fur, 2, 2)
        _px(d, gx - 3, ry - 3, (248, 244, 236, 255), 1, 1)

    elif biome == "swamp":
        # Лягушка приседает, прыгает дугой, а по пруду бегут расширяющиеся круги от капель!
        frog_arc = [(40, 0), (40, 1), (42, -4), (44, -5), (46, -2), (46, 0), (43, 0), (40, 0)]
        gx, fdy = frog_arc[fi]
        ry = gy + fdy
        _px(d, gx - 2, ry - 3, (186, 134, 52, 255), 4, 3)
        _px(d, gx - 1, ry - 4, (238, 192, 92, 255), 1, 1)
        _px(d, gx + 1, ry - 4, (238, 192, 92, 255), 1, 1)
        # Расширяющиеся круги на воде пруда (2 независимых центра)
        r1 = (fi % 4) * 2 + 1
        r2 = ((fi + 2) % 4) * 2 + 1
        _px(d, 56 - r1 // 2, gy, (148, 228, 248, 255), r1, 1)
        _px(d, 68 - r2 // 2, gy, (132, 214, 240, 235), r2, 1)

    elif biome == "storm":
        # Крипер шагает к домику и вспыхивает белым (шипит!) прямо в момент удара молнии!
        cx_steps = [70, 70, 71, 71, 72, 72, 71, 70]
        gx = cx_steps[fi]
        sizzle = fi in (2, 5)
        cr = (228, 255, 224, 255) if sizzle else (52, 152, 52, 255)
        _px(d, gx - 2, gy - 8, cr, 4, 4)
        _px(d, gx - 1, gy - 4, cr, 2, 4)
        _px(d, gx - 1, gy - 7, (12, 16, 12, 255), 1, 1)
        _px(d, gx + 1, gy - 7, (12, 16, 12, 255), 1, 1)
        _px(d, gx, gy - 6, (12, 16, 12, 255), 1, 2)


def _draw_heart(d, gx, gy, filled):
    ol = (18, 12, 20, 255)
    red = (232, 38, 48, 255) if filled else (54, 48, 62, 255)
    hi = (255, 166, 172, 255) if filled else (74, 68, 84, 255)
    _px(d, gx, gy, ol, 2, 1); _px(d, gx + 3, gy, ol, 2, 1)
    _px(d, gx - 1, gy + 1, ol, 7, 2); _px(d, gx, gy + 3, ol, 5, 1)
    _px(d, gx + 1, gy + 4, ol, 3, 1); _px(d, gx + 2, gy + 5, ol, 1, 1)
    _px(d, gx, gy + 1, red, 2, 2); _px(d, gx + 3, gy + 1, red, 2, 2)
    _px(d, gx + 2, gy + 2, red, 1, 2); _px(d, gx + 1, gy + 3, red, 3, 1)
    _px(d, gx + 2, gy + 4, red, 1, 1); _px(d, gx + 1, gy + 1, hi, 1, 1)


def _draw_mini_icon(d, cx, cy, cat, is_day=True):
    sun_c, sun_hi = (255, 214, 38, 255), (255, 246, 150, 255)
    cl_hi, cl_sh = (240, 246, 255, 255), (164, 182, 210, 255)
    if cat == "clear":
        if is_day:
            _px(d, cx - 2, cy - 2, sun_c, 5, 5)
            _px(d, cx - 1, cy - 1, sun_hi, 3, 3)
            for dx, dy in ((0, -4), (0, 4), (-4, 0), (4, 0)):
                _px(d, cx + dx, cy + dy, sun_c, 1, 1)
        else:
            _px(d, cx - 2, cy - 2, (250, 232, 130, 255), 4, 4)
            _px(d, cx, cy - 2, (24, 32, 54, 255), 2, 2)
    elif cat == "partly_cloudy":
        _px(d, cx - 3, cy - 3, sun_c, 4, 4)
        _px(d, cx - 2, cy, cl_hi, 6, 2)
        _px(d, cx - 3, cy + 1, cl_sh, 8, 2)
    else:
        dark = cat in ("rain", "storm")
        c1 = (182, 196, 218, 255) if dark else cl_hi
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


def _encode_frames(frames: list[Image.Image], durations: list[int], encode_gif_fn=None, colors: int = 96) -> bytes:
    if encode_gif_fn is not None:
        return encode_gif_fn(frames, durations, colors=colors, dither=Image.Dither.NONE)
    buf = io.BytesIO()
    pal = [f.convert("P", palette=Image.Palette.ADAPTIVE, colors=colors, dither=Image.Dither.NONE) for f in frames]
    pal[0].save(buf, format="GIF", save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True)
    return buf.getvalue()


# -------------------- ЭКРАН 1: ПОГОДА MINECRAFT SURVIVAL --------------------

def render_minecraft_weather_gif(data, ui_lang: str = "ru", encode_gif_fn=None) -> bytes:
    """Рендерит 8-кадровый живой GIF погоды (6 биомов, пиксельные цифры, инфографика справа, световой день внизу)."""
    lg = ui_lang if ui_lang in ("ru", "en", "zh") else "ru"
    is_cjk = lg == "zh"
    biome = _choose_biome(getattr(data, "category", "partly_cloudy"), float(getattr(data, "temp_c", 0.0)))
    is_day = bool(getattr(data, "is_day", True))

    f_city = _load_font(15, bold=True, cjk=is_cjk)
    f_sm = _load_font(10, bold=True, cjk=is_cjk)

    base = Image.new("RGBA", (SIZE, SIZE), (8, 14, 34, 255))
    d = ImageDraw.Draw(base)

    # 1. Ступенчатое пиксельное небо
    bands = _sky_palette(biome, is_day)
    bh = 160 // len(bands)
    for i, col in enumerate(bands):
        d.rectangle((0, i * bh, SIZE, (i + 1) * bh + 2), fill=(*col, 255))

    # 2. Горы / Пирамида
    if biome == "desert":
        for step in range(16):
            _px(d, 46 + step, 74 - step, (206, 178, 122, 255), 32 - step * 2, 1)
            _px(d, 46 + step, 74 - step, (226, 202, 148, 255), max(1, (32 - step * 2) // 2), 1)
    else:
        hc = (24, 44, 82, 255) if not is_day else (
            (156, 134, 118, 255) if biome == "autumn" else (
                (62, 86, 94, 255) if biome == "swamp" else (
                    (74, 146, 114, 255) if biome == "plains" else (92, 128, 166, 255)
                )
            )
        )
        prof = [58, 56, 54, 52, 54, 57, 60, 62, 60, 56, 54, 53, 55, 58, 60, 58, 55, 54, 56, 58]
        for i, hy in enumerate(prof):
            _px(d, i * 6, hy, hc, 6, 76 - hy)

    ground_y = 74
    if biome == "snowy_taiga":
        for tx, tt in ((7, 7), (18, 6), (29, 7), (41, 5), (82, 6), (114, 6)):
            _draw_spruce(d, tx, ground_y, tt, snowy=True, is_day=is_day)
    elif biome == "desert":
        for cx, ch in ((12, 12), (28, 9), (42, 13), (82, 10)):
            _draw_cactus(d, cx, ground_y, ch)
    elif biome == "autumn":
        _draw_oak(d, 10, ground_y, True, "autumn_orange")
        _draw_oak(d, 26, ground_y, True, "autumn_gold")
        _draw_oak(d, 42, ground_y, True, "autumn_orange")
        _draw_oak(d, 80, ground_y, True, "autumn_gold")
        _draw_oak(d, 114, ground_y, True, "autumn_orange")
    elif biome == "swamp":
        for tx in (10, 26, 40, 82, 114):
            _draw_oak(d, tx, ground_y, True, "swamp")
    elif biome == "plains":
        for tx in (10, 26, 42, 78, 112):
            _draw_oak(d, tx, ground_y, is_day, "green")
        for fx, fc in ((18, (238, 68, 68, 255)), (35, (250, 224, 52, 255)), (68, (238, 68, 68, 255))):
            _px(d, fx, ground_y - 1, fc, 1, 1)

    _draw_ground(d, ground_y, 13, biome, is_day)
    _draw_ground(d, 116, 4, biome, is_day)

    # 3. Верхняя полоса: Пин + Город
    d.rectangle((0, 0, SIZE, 24), fill=(8, 14, 30, 165))
    _px(d, 4, 3, (226, 240, 255, 255), 3, 4)
    _px(d, 5, 4, (20, 34, 62, 255), 1, 1)
    _px(d, 5, 7, (226, 240, 255, 255), 1, 2)
    _text_out(d, (20, 4), str(data.city)[:13], f_city, (248, 252, 255, 255), thick=2)

    # 4. Инфографика в ПРАВОМ ВЕРХНЕМ УГЛУ (Ветер / Влажность / AQI)
    aqi_val = data.aqi if getattr(data, "aqi", None) is not None else 25
    d.rounded_rectangle((154, 26, 235, 86), radius=5, fill=(10, 18, 36, 215), outline=(74, 126, 188, 255), width=1)
    # Ветер
    _px(d, 80, 17, (86, 206, 255, 255), 4, 1)
    _px(d, 79, 19, (86, 206, 255, 255), 5, 1)
    _px(d, 80, 21, (56, 168, 232, 255), 3, 1)
    _draw_pixel_text(d, 174, 34, f"{data.wind_ms:.1f}", scale=2, fill=(242, 248, 255, 255))
    # Влажность
    _px(d, 81, 26, (56, 189, 248, 255), 1, 1)
    _px(d, 80, 27, (56, 189, 248, 255), 3, 3)
    _px(d, 81, 28, (176, 238, 255, 255), 1, 1)
    _draw_pixel_text(d, 174, 52, f"{int(data.humidity)}%", scale=2, fill=(156, 224, 255, 255))
    # AQI
    aqi_c = (74, 222, 128, 255) if aqi_val <= 40 else ((250, 204, 21, 255) if aqi_val <= 70 else (248, 113, 113, 255))
    _px(d, 80, 35, aqi_c, 3, 2)
    _px(d, 79, 37, aqi_c, 3, 2)
    _draw_pixel_text(d, 174, 70, f"{int(aqi_val)}", scale=2, fill=aqi_c)
    d.text((210, 71), "AQI", font=f_sm, fill=(148, 176, 208, 255))

    # 5. Крупная ПИКСЕЛЬНАЯ температура + Ощущается
    t_int = int(round(data.temp_c))
    f_int = int(round(data.feels_like_c))
    t_str = f"{t_int:+d}°" if t_int != 0 else "0°"
    t_scale = 4 if len(t_str) >= 4 else 5
    _draw_pixel_text(d, 10, 32, t_str, scale=t_scale, fill=(255, 255, 255, 255))
    _text_out(d, (10, 74), tr(lg, "w_feels"), f_sm, (196, 222, 248, 255), thick=1)
    _draw_pixel_text(d, 50, 74, f"{f_int:+d}°" if f_int != 0 else "0°", scale=2, fill=(232, 244, 255, 255))

    # 6. 5 сердечек (качество воздуха AQI)
    hearts = 5 if aqi_val <= 35 else (4 if aqi_val <= 55 else (3 if aqi_val <= 80 else 2))
    for i in range(5):
        _draw_heart(d, 5 + i * 8, 73, filled=(i < hearts))

    # 7. Шкала СВЕТОВОГО ДНЯ (золотая днём / индиго ночью + маркер солнца/луны + длительность)
    daylight_pct = int(getattr(data, "daylight_pct", 50))
    daylight_lbl = str(getattr(data, "daylight_label", "08:00"))
    bx0, by0, bw, bh_bar = 8, 161, 224, 9
    d.rectangle((bx0, by0, bx0 + bw, by0 + bh_bar), fill=(16, 20, 34, 255), outline=(8, 12, 20, 255), width=1)
    fill_w = max(4, int((bw - 2) * max(0, min(100, daylight_pct)) / 100))
    bar_main, bar_hi = ((245, 184, 38, 255), (255, 232, 118, 255)) if is_day else ((98, 116, 242, 255), (166, 182, 255, 255))
    d.rectangle((bx0 + 1, by0 + 1, bx0 + 1 + fill_w, by0 + bh_bar - 1), fill=bar_main)
    d.rectangle((bx0 + 1, by0 + 1, bx0 + 1 + fill_w, by0 + 2), fill=bar_hi)
    for seg in range(1, 10):
        sx = bx0 + int(bw * seg / 10)
        d.line((sx, by0 + 1, sx, by0 + bh_bar - 1), fill=(18, 22, 34, 190), width=1)
    mx = bx0 + 1 + fill_w
    d.rectangle((mx - 3, by0 - 1, mx + 3, by0 + bh_bar + 1), fill=(255, 244, 162, 255) if is_day else (216, 230, 255, 255), outline=(14, 18, 30, 255))
    _draw_pixel_text(d, SIZE // 2, by0 - 5, daylight_lbl, scale=1, fill=(255, 242, 178, 255) if is_day else (196, 214, 255, 255), align="center")

    # 8. 6-слотовый хотбар Minecraft = Почасовой прогноз на 6 часов
    hb_x0, hb_y0, sw, sh, gap = 6, 174, 36, 56, 2
    labels = (data.next_hours_labels or ["06", "07", "08", "09", "10", "11"])[:6]
    probs = (data.next_hours_prob or [0] * 6)[:6]
    temps = (data.next_hours_temp or [data.temp_c] * 6)[:6]
    cats = (data.next_hours_cats or [data.category] * 6)[:6]
    for i in range(6):
        sx, sy = hb_x0 + i * (sw + gap), hb_y0
        is_sel = (i == 0)
        bo = (232, 240, 255, 255) if is_sel else (22, 28, 42, 255)
        bi = (142, 156, 182, 255) if is_sel else (86, 98, 124, 255)
        bg = (26, 36, 62, 242) if is_sel else (18, 26, 46, 238)
        d.rectangle((sx, sy, sx + sw, sy + sh), fill=bg, outline=bo, width=2 if is_sel else 1)
        d.rectangle((sx + 2, sy + 2, sx + sw - 2, sy + sh - 2), outline=bi, width=1)
        hr = labels[i] if i < len(labels) else f"+{i+1}"
        _draw_pixel_text(d, sx + sw // 2, sy + 5, hr, scale=1, fill=(186, 212, 244, 255), align="center")
        _draw_mini_icon(d, (sx + sw // 2) // P, (sy + 26) // P, cats[i] if i < len(cats) else data.category, is_day=is_day)
        ti = int(round(temps[i] if i < len(temps) else data.temp_c))
        _draw_pixel_text(d, sx + sw // 2, sy + 40, f"{ti:+d}°" if ti != 0 else "0°", scale=1, fill=(248, 252, 255, 255), align="center")
        pr = probs[i] if i < len(probs) else 0
        if pr >= 15:
            bc = (182, 108, 255, 255) if pr >= 70 else ((56, 189, 248, 255) if pr >= 40 else (72, 132, 224, 255))
            bw_p = max(4, int((sw - 6) * min(100, pr) / 100))
            d.rectangle((sx + 3, sy + sh - 5, sx + 3 + bw_p, sy + sh - 3), fill=bc)

    # 9. 8 кадров живой независимой анимации
    frames: list[Image.Image] = []
    particles = [(10, 22), (26, 34), (44, 18), (60, 28), (74, 16), (18, 52), (38, 48), (54, 56), (68, 44), (82, 52), (14, 64), (48, 62)]
    for fi in range(8):
        fr = base.copy()
        # В грозу: мягкая подсветка неба на пиках 2-х разных молний (кадры 2 и 5)
        if biome == "storm" and fi in (2, 5):
            flash = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
            ImageDraw.Draw(flash).rectangle((0, 24, SIZE, 146), fill=(182, 198, 255, 48))
            fr = Image.alpha_composite(fr, flash)
        fd = ImageDraw.Draw(fr)

        # В грозу ели качаются от ветра!
        if biome == "storm":
            sway = 1 if fi in (1, 2, 5, 6) else 0
            for tx, tt in ((7, 7), (18, 6), (29, 7), (41, 5), (82, 6), (114, 6)):
                _draw_spruce(fd, tx, ground_y, tt, snowy=False, is_day=is_day, sway=sway)

        # Солнце / луна + звёзды
        if is_day and biome in ("plains", "desert", "autumn"):
            pulse = 1 if fi in (1, 2, 5, 6) else 0
            _px(fd, 60 - pulse, 14 - pulse, (255, 232, 118, 85), 10 + pulse * 2, 10 + pulse * 2)
            _px(fd, 62, 16, (255, 224, 68, 255), 6, 6)
            _px(fd, 63, 17, (255, 248, 178, 255), 4, 4)
        elif not is_day:
            _px(fd, 60, 16, (238, 244, 255, 255), 6, 6)
            _px(fd, 61, 17, (198, 212, 236, 255), 2, 2)
            _px(fd, 63, 19, (184, 198, 224, 255), 2, 2)
            for k, (sx, sy) in enumerate(((22, 16), (48, 24), (54, 14), (72, 26), (38, 46), (66, 42))):
                col_s = (255, 252, 215, 255) if (fi + k * 2) % 3 == 0 else (128, 156, 206, 200)
                _px(fd, sx, sy, col_s, 1, 1)

        # Облако плывёт плавно в ОДНУ сторону (слева направо, не дёргается туда-сюда!)
        if biome != "desert":
            dark = biome in ("storm", "swamp")
            cl_hi = (176, 190, 214, 255) if dark else (246, 250, 255, 255)
            cl_sh = (94, 108, 134, 255) if dark else (164, 184, 214, 255)
            gx_c = 46 + fi * 2
            if gx_c < 64:
                _px(fd, gx_c + 1, 31, cl_sh, 14, 2)
                _px(fd, gx_c, 28, cl_hi, 16, 3)
                _px(fd, gx_c + 3, 26, cl_hi, 9, 2)

        _draw_cabin(fd, ox=92, by=ground_y, biome=biome, is_day=is_day, fi=fi)
        _draw_mob_lifelike(fd, biome, is_day, ground_y, fi)

        # Погодные частицы
        if biome == "snowy_taiga":
            for k, (px0, py0) in enumerate(particles):
                spd = 7 if k % 2 == 0 else 4  # 2 слоя глубины!
                fy = (py0 + fi * spd + k * 3) % 58 + 14
                fx = (px0 + fi + int(math.sin((fi + k) * 0.7) * 2)) % 114
                if fx >= 74 and fy <= 45:
                    continue
                if k % 3 == 0:
                    _px(fd, fx - 1, fy, (244, 250, 255, 255), 3, 1)
                    _px(fd, fx, fy - 1, (244, 250, 255, 255), 1, 3)
                else:
                    _px(fd, fx, fy, (196, 232, 255, 255), 1, 1)
        elif biome in ("swamp", "storm"):
            for k, (px0, py0) in enumerate(particles):
                ry = (py0 + fi * 10 + k * 4) % 58 + 14
                rx = (px0 - fi * 2) % 114
                if rx >= 74 and ry <= 45:
                    continue
                fd.line((rx * P, ry * P, (rx - 1) * P, (ry + 3) * P), fill=(86, 206, 255, 235), width=2)
            # Брызги дождя на земле и крыше
            for spx in (20 + fi * 9, 48 + (fi * 7) % 30, 96 + (fi * 3) % 14):
                _px(fd, spx % 112, ground_y - 1, (164, 232, 255, 220), 1, 1)
            # Многофазная ветвистая молния в 2 разных местах!
            if biome == "storm":
                if fi == 1:
                    # Зарождение молнии (тусклый лидер)
                    fd.line((124, 62, 118, 92, 126, 92, 120, 116), fill=(255, 246, 178, 160), width=2)
                elif fi == 2:
                    # Главный удар + боковая ветка!
                    bolt = [(126, 62), (116, 90), (126, 90), (116, 128), (138, 84), (128, 84)]
                    fd.polygon(bolt, fill=(255, 242, 92, 255))
                    fd.line((124, 92, 138, 112), fill=(255, 250, 178, 255), width=2)
                elif fi == 5:
                    # Второй удар в другой части неба!
                    bolt2 = [(76, 64), (68, 88), (76, 88), (68, 118), (86, 82), (78, 82)]
                    fd.polygon(bolt2, fill=(255, 248, 132, 255))
        elif biome == "autumn":
            lcols = [(238, 124, 34, 255), (250, 198, 44, 255), (206, 74, 32, 255)]
            for k, (px0, py0) in enumerate(particles[:8]):
                ly = (py0 + fi * 5 + k * 4) % 54 + 18
                lx = (px0 + fi * 3 + int(math.sin((fi + k) * 1.1) * 3)) % 112
                if lx >= 74 and ly <= 45:
                    continue
                _px(fd, lx, ly, lcols[k % 3], 2 if (fi + k) % 2 == 0 else 1, 1)
        elif biome == "desert":
            for k, (px0, py0) in enumerate(particles[:8]):
                sy = (py0 + k * 3) % 44 + 28
                sx = (px0 + fi * 6) % 114
                if sx >= 74 and sy <= 45:
                    continue
                _px(fd, sx, sy, (248, 224, 152, 210), 2, 1)

        frames.append(fr.convert("RGB"))

    return _encode_frames(frames, [175] * 8, encode_gif_fn=encode_gif_fn, colors=96)


# -------------------- ЭКРАН 2: ПОЛНОЭКРАННЫЙ РАДАР С РЕАЛЬНОЙ КАРТОЙ (БЕЗ КРУТЯШКИ!) --------------------

def _fetch_city_map_tile(lat: float, lon: float, zoom: int = 10) -> Image.Image | None:
    """Скачивает и кэширует реальную карту города (ESRI World Dark Gray Base / OSM, без API-ключей)."""
    n = 2 ** zoom
    xtile = int((lon + 180.0) / 360.0 * n)
    lat_rad = math.radians(lat)
    ytile = int((1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n)
    key = (zoom, xtile, ytile)
    if key in _MAP_TILE_CACHE:
        return _MAP_TILE_CACHE[key]

    urls = [
        f"https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{zoom}/{ytile}/{xtile}",
        f"https://tile.openstreetmap.org/{zoom}/{xtile}/{ytile}.png",
    ]
    s = requests.Session()
    s.trust_env = False
    for url in urls:
        try:
            r = s.get(url, headers={"User-Agent": "SmallTV-Ultra/2.0"}, timeout=5)
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            px = im.load()
            out = Image.new("RGB", im.size)
            opx = out.load()
            if "arcgisonline" in url:
                for y in range(im.height):
                    for x in range(im.width):
                        r0, g0, b0 = px[x, y]
                        lum = int(0.3 * r0 + 0.59 * g0 + 0.11 * b0)
                        if lum < 32:
                            opx[x, y] = (7, 19, 40)
                        elif lum < 52:
                            opx[x, y] = (18, 38, 68)
                        elif lum < 68:
                            opx[x, y] = (34, 68, 108)
                        else:
                            v = min(255, int(lum * 2.1))
                            opx[x, y] = (v // 2, int(v * 0.78), v)
            else:
                for y in range(im.height):
                    for x in range(im.width):
                        r0, g0, b0 = px[x, y]
                        if b0 > r0 + 12 and r0 < 200:
                            opx[x, y] = (7, 19, 40)
                        elif r0 > 245 and g0 > 245 and b0 > 245:
                            opx[x, y] = (92, 152, 206)
                        else:
                            opx[x, y] = (20, 42, 72)
            tile = out.resize((184, 184), Image.Resampling.LANCZOS)
            _MAP_TILE_CACHE[key] = tile
            return tile
        except Exception as exc:
            logger.debug("Тайл карты %s недоступен: %s", url, exc)
    return None


def _draw_organic_precip_front(
    probs: list[int],
    frame_idx: int,
    cx_px: int,
    cy_px: int,
    rad_px: int,
) -> Image.Image:
    """Генерирует реалистичные рваные метео-фронты (как на настоящем доплеровском радаре) с плавным дрейфом по ветру."""
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    max_p = max(probs) if probs else 0
    if max_p < 12:
        return layer

    # Рисуем органические скопления мелких метео-пикселей (а не ровные кружки!) на сетке 2×2
    d = ImageDraw.Draw(layer)
    drift_x = int((frame_idx - 3.5) * 3.2)
    drift_y = int((frame_idx - 3.5) * -1.4)

    # 3 атмосферных фронта с рваными краями (несколько вытянутых ячеек вдоль линии фронта)
    front_seeds = [
        # (x_off, y_off, prob_idx, len_cells, angle)
        (-42, -24, 0, 9, 0.75),
        (-36, 26, 1, 11, -0.45),
        (18, 22, 2, 8, -0.65),
        (24, -18, 3, 6, 0.40),
    ]
    for fx, fy, pidx, count, ang in front_seeds:
        pr = probs[pidx % len(probs)]
        if pr < 15:
            continue
        for c in range(count):
            t = (c - count / 2.0) * 5.2
            # Естественный изгиб и зернистость фронта
            wobble = math.sin(c * 1.7 + pidx) * 6.0
            px = cx_px + fx + drift_x + int(math.cos(ang) * t - math.sin(ang) * wobble)
            py = cy_px + fy + drift_y + int(math.sin(ang) * t + math.cos(ang) * wobble)

            # Ядро в середине фронта интенсивнее, края рваные и полупрозрачные
            edge_factor = 1.0 - abs(c - count / 2.0) / (count / 1.6)
            local_p = pr * (0.55 + 0.55 * max(0.0, edge_factor))
            r_out = 9 if local_p >= 60 else 6
            d.ellipse((px - r_out, py - r_out, px + r_out, py + r_out), fill=(74, 178, 232, 95))
            if local_p >= 40:
                d.ellipse((px - 6, py - 6, px + 6, py + 6), fill=(62, 222, 98, 175))
            if local_p >= 68:
                d.ellipse((px - 4, py - 4, px + 4, py + 4), fill=(248, 228, 56, 220))
            if local_p >= 82:
                d.ellipse((px - 2, py - 2, px + 2, py + 2), fill=(248, 118, 44, 240))

    # Лёгкое размытие + пикселизация 2×2 для аутентичного доплеровского рельефа!
    layer = layer.filter(ImageFilter.GaussianBlur(radius=1.1))
    cmask = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(cmask).ellipse((cx_px - rad_px + 2, cy_px - rad_px + 2, cx_px + rad_px - 2, cy_px + rad_px - 2), fill=255)
    r_ch, g_ch, b_ch, a_ch = layer.split()
    return Image.merge("RGBA", (r_ch, g_ch, b_ch, ImageChops.multiply(a_ch, cmask)))


def render_radar_gif(data, ui_lang: str = "ru", encode_gif_fn=None) -> bytes:
    """Рендерит 8-кадровый полноэкранный радар осадков с реальной картой города (без крутящегося луча)."""
    lg = ui_lang if ui_lang in ("ru", "en", "zh") else "ru"
    is_cjk = lg == "zh"
    f_title = _load_font(20, bold=True, cjk=is_cjk)
    f_meta = _load_font(11, bold=True, cjk=is_cjk)

    lat = float(getattr(data, "lat", 55.0084))
    lon = float(getattr(data, "lon", 82.9357))
    probs = (getattr(data, "next_hours_prob", None) or [0] * 6)[:6]
    max_p = max(probs) if probs else 0
    precip_mm = float(getattr(data, "precipitation_mm", 0.0))

    map_img = _fetch_city_map_tile(lat, lon, zoom=10)
    cx_px, cy_px, rad_px = 120, 126, 82
    cx, cy, rad = 60, 63, 41

    base = Image.new("RGBA", (SIZE, SIZE), (6, 14, 30, 255))
    d = ImageDraw.Draw(base)

    # Двойная пиксельная рамка + техно-метки
    d.rectangle((4, 4, SIZE - 5, SIZE - 5), fill=(7, 16, 34, 255), outline=(66, 146, 232, 255), width=4)
    d.rectangle((10, 10, SIZE - 11, SIZE - 11), outline=(22, 52, 92, 255), width=2)
    for gy in (18, 22, 26, 32, 84, 88, 92):
        _px(d, 7, gy, (44, 112, 182, 200), 1, 1)
        _px(d, 112, gy, (44, 112, 182, 200), 1, 1)
    for gx in (18, 22, 26, 90, 94, 98, 102):
        _px(d, gx, 112, (44, 112, 182, 180), 1, 1)

    for g in range(18, SIZE - 16, 16):
        d.line((g, 36, g, SIZE - 16), fill=(11, 26, 50, 255), width=1)
        d.line((14, g, SIZE - 14, g), fill=(11, 26, 50, 255), width=1)

    # Реальная карта города в круге радара
    if map_img is not None:
        mask = Image.new("L", (184, 184), 0)
        ImageDraw.Draw(mask).ellipse((10, 10, 174, 174), fill=255)
        base.paste(map_img.convert("RGBA"), (cx_px - 92, cy_px - 92), mask)

    _text_out(d, (SIZE // 2, 11), tr(lg, "w_radar"), f_title, (242, 248, 255, 255), outline=(4, 10, 22, 255), thick=2, anchor="ma")
    _draw_pixel_text(d, 16, 204, f"{max_p}%", scale=3, fill=(166, 232, 255, 255), outline=(4, 10, 22, 255))
    mm_txt = f"{data.city[:10]} • {precip_mm:.1f}мм" if precip_mm > 0 else f"{data.city[:10]} • {tr(lg, 'w_dry')}"
    _text_out(d, (SIZE - 16, 210), mm_txt, f_meta, (152, 202, 238, 255), outline=(4, 10, 22, 255), thick=1, anchor="ra")

    # 8 кадров плавно дрейфующих реалистичных фронтов осадков поверх карты (БЕЗ крутяшки!)
    frames: list[Image.Image] = []
    for fi in range(8):
        fr = base.copy()
        front = _draw_organic_precip_front(probs, fi, cx_px, cy_px, rad_px)
        fr = Image.alpha_composite(fr, front)
        fd = ImageDraw.Draw(fr)

        # Пиксельная шкала колец и перекрестие поверх фронтов
        for r_ring, col_r in ((rad, (84, 204, 252, 255)), (rad * 2 // 3, (46, 126, 188, 170)), (rad // 3, (46, 126, 188, 170))):
            steps = r_ring * 8
            for s in range(steps):
                a = s * math.tau / steps
                _px(fd, cx + int(round(math.cos(a) * r_ring)), cy + int(round(math.sin(a) * r_ring)), col_r, 1, 1)
        fd.line((cx_px - rad_px, cy_px, cx_px + rad_px, cy_px), fill=(48, 132, 198, 165), width=2)
        fd.line((cx_px, cy_px - rad_px, cx_px, cy_px + rad_px), fill=(48, 132, 198, 165), width=2)
        # Мягкий пульсирующий маячок центра города
        r_dot = 4 if fi in (0, 1, 4, 5) else 3
        fd.ellipse((cx_px - r_dot, cy_px - r_dot, cx_px + r_dot, cy_px + r_dot), fill=(156, 252, 232, 255), outline=(14, 42, 68, 255))

        frames.append(fr.convert("RGB"))

    return _encode_frames(frames, [220] * 8, encode_gif_fn=encode_gif_fn, colors=128)
