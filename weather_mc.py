"""Minecraft Survival + HUD и Windy-стиль Радар v3.1 (100% бесшовные 12-кадровые циклы, 240×240)."""

from __future__ import annotations

import io
import logging
import math
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont
import requests

from i18n import tr

logger = logging.getLogger("smalltv.weather_mc")

SIZE = 240
P = 2  # 120×120 логических пикселей -> 240×240
N_FRAMES = 12  # 12 кадров — кратно 2, 3, 4, 6 -> идеально плавные бесшовные циклы!

_MAP_TILE_CACHE: dict[tuple[str, int, int, int], Image.Image] = {}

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

    # Периодичное мягкое мерцание (кратно 12)
    flick = (fi % 3) != 1
    warm = (not is_day) or biome in ("snowy_taiga", "storm", "swamp")
    win_c = ((255, 210, 78, 255) if flick else (255, 180, 50, 255)) if warm else (122, 190, 238, 255)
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
        _px(d, ox + 8, by - 4, (112, 76, 42, 255), 1, 2)
        _px(d, ox + 8, by - 5, (255, 212, 56, 255) if flick else (255, 138, 36, 255), 1, 1)
        # Бесшовные искорки (период 4, кратно 12)
        sp_ph = fi % 4
        if sp_ph > 0:
            _px(d, ox + 8 + (sp_ph % 2), by - 5 - sp_ph, (255, 188, 72, 220), 1, 1)

    _px(d, ox + 14, by - 18, stone_c, 3, 6)
    for step in range(6):
        rw = 20 - step * 2
        _px(d, ox + step, by - 10 - step, roof_c, rw, 1)
        if snowy:
            _px(d, ox + step, by - 11 - step, snow_c, rw, 1)
    _px(d, ox + 9, by - 12, win_c, 2, 2)

    # Идеально бесшовный дым: 3 клуба со сдвигом 4 кадра (3 × 4 = 12 = N_FRAMES!)
    smoke_c = (212, 226, 242, 210) if is_day else (154, 174, 206, 195)
    for k in range(3):
        ph = (fi + k * 4) % N_FRAMES
        sx = ox + 15 + int(round(math.sin(ph / N_FRAMES * math.tau) * 1.2)) + (ph // 4)
        sy = by - 19 - ph
        if sy > 44:  # Не залезаем на инфографику справа сверху
            _px(d, sx, sy, smoke_c, 2 if ph < 7 else 1, 1)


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


def _draw_mob_seamless(d, biome, is_day, gy, fi):
    """12-кадровые бесшовные живые анимации мобов (замкнутые траектории, без скачка на стыке 11->0!)."""
    t = fi / N_FRAMES * math.tau

    if biome == "snowy_taiga":
        # Скелет: плавно дышит, осматривается и натягивает лук в середине цикла (кадры 4..8)
        gx = 76
        ol, bn, bow = (16, 18, 28, 255), (232, 236, 242, 255), (146, 98, 52, 255)
        breath = -1 if fi in (5, 6, 7) else 0
        _px(d, gx - 2, gy - 8 + breath, ol, 6, 4)
        _px(d, gx - 1, gy - 7 + breath, bn, 4, 3)
        look = -1 if 3 <= fi <= 8 else 0
        _px(d, gx - 1 + look, gy - 6 + breath, ol, 1, 1)
        _px(d, gx + 2 + look, gy - 6 + breath, ol, 1, 1)
        _px(d, gx - 1, gy - 4, bn, 4, 2)
        _px(d, gx - 1, gy - 2, bn, 1, 2)
        _px(d, gx + 2, gy - 2, bn, 1, 2)
        if 4 <= fi <= 8:
            _px(d, gx - 4, gy - 6, bow, 1, 4)
            _px(d, gx - 3, gy - 4, bn, 2, 1)

        # Летучая мышь: идеально замкнутая параметрическая восьмёрка (Lissajous)!
        bx = 58 + int(round(math.sin(t) * 9))
        by = gy - 15 + int(round(math.sin(2 * t) * 4))
        _px(d, bx, by, (44, 38, 56, 255), 3, 2)
        _px(d, bx, by, (248, 92, 92, 255), 1, 1)
        _px(d, bx + 2, by, (248, 92, 92, 255), 1, 1)
        wy = by - 2 if (fi % 3 == 0) else (by if (fi % 3 == 1) else by + 1)
        _px(d, bx - 2, wy, (28, 24, 38, 255), 2, 1)
        _px(d, bx + 3, wy, (28, 24, 38, 255), 2, 1)

    elif biome == "plains":
        # Овечка плавно наклоняет голову, щиплет травку (4..8) и поднимает обратно к кадру 11->0
        gx = 58
        grazing = 4 <= fi <= 8
        chew = 1 if fi in (5, 7) else 0
        _px(d, gx - 3, gy - 5, (246, 248, 252, 255), 6, 4)
        _px(d, gx - 3, gy - 2, (214, 222, 234, 255), 6, 1)
        head_y = (gy - 3 + chew) if grazing else (gy - 5 if fi in (3, 9) else gy - 6)
        _px(d, gx + 2, head_y, (224, 186, 160, 255), 3, 3)
        _px(d, gx + 4, head_y + 1, (24, 24, 30, 255), 1, 1)
        _px(d, gx - 2, gy - 1, (84, 68, 58, 255), 1, 2)
        _px(d, gx + 1, gy - 1, (84, 68, 58, 255), 1, 2)
        # Пчела: идеально замкнутая восьмёрка вокруг цветов!
        bx = 40 + int(round(math.sin(t) * 8))
        by = gy - 9 + int(round(math.sin(2 * t) * 3))
        _px(d, bx, by, (250, 210, 44, 255), 4, 2)
        _px(d, bx + 1, by, (46, 36, 28, 255), 1, 2)
        _px(d, bx + 3, by, (46, 36, 28, 255), 1, 2)
        _px(d, bx + 1, by - (2 if fi % 2 == 0 else 1), (226, 244, 255, 240), 2, 1)

    elif biome == "autumn":
        gx = 63
        pounce = -2 if fi in (6, 7) else (-1 if fi in (5, 8) else 0)
        tail_up = -1 if (fi % 4) in (1, 2) else 0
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
        # Замкнутый цикл: сидит (0..3), прыгает туда (4..6), сидит (7..8), прыгает обратно (9..11 -> 0)!
        arc = [
            (56, 0), (56, 0), (56, 0), (56, 1),
            (58, -3), (61, -5), (63, -2), (64, 0),
            (64, 0), (62, -3), (59, -4), (57, -1),
        ]
        gx, jdy = arc[fi]
        ry = gy + jdy
        fur, ear = (222, 198, 152, 255), (196, 168, 122, 255)
        _px(d, gx - 2, ry - 4, fur, 4, 3)
        _px(d, gx + 1, ry - 6 - (1 if fi == 1 else 0), ear, 1, 2)
        _px(d, gx + 2, ry - 5, fur, 2, 2)
        _px(d, gx - 3, ry - 3, (248, 244, 236, 255), 1, 1)

    elif biome == "swamp":
        # Замкнутый прыжок лягушки туда-обратно + 3 идеально бесшовных круга на воде (период 4)!
        f_arc = [
            (40, 0), (40, 0), (40, 1), (42, -4),
            (44, -5), (45, -2), (45, 0), (45, 0),
            (45, 1), (43, -3), (41, -3), (40, 0),
        ]
        gx, fdy = f_arc[fi]
        ry = gy + fdy
        _px(d, gx - 2, ry - 3, (186, 134, 52, 255), 4, 3)
        _px(d, gx - 1, ry - 4, (238, 192, 92, 255), 1, 1)
        _px(d, gx + 1, ry - 4, (238, 192, 92, 255), 1, 1)
        for k, rx_c in enumerate((54, 62, 70)):
            r = ((fi + k * 4) % 4) * 2 + 1
            _px(d, rx_c - r // 2, gy, (148, 228, 248, 245), r, 1)

    elif biome == "storm":
        # Крипер плавно шагает по замкнутому маршруту и вспыхивает на ударах молний (кадры 2 и 8)!
        gx = 70 + int(round(math.sin(t) * 2))
        sizzle = fi in (2, 8)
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


# -------------------- ЭКРАН 1: ПОГОДА MINECRAFT SURVIVAL (БЕСШОВНЫЕ 12 КАДРОВ) --------------------

def render_minecraft_weather_gif(data, ui_lang: str = "ru", encode_gif_fn=None) -> bytes:
    """Рендерит математически бесшовный 12-кадровый GIF погоды (6 биомов, пиксельные цифры, световой день)."""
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

    # 3. Верхняя полоса + Инфографика справа сверху
    d.rectangle((0, 0, SIZE, 24), fill=(8, 14, 30, 165))
    _px(d, 4, 3, (226, 240, 255, 255), 3, 4)
    _px(d, 5, 4, (20, 34, 62, 255), 1, 1)
    _px(d, 5, 7, (226, 240, 255, 255), 1, 2)
    _text_out(d, (20, 4), str(data.city)[:13], f_city, (248, 252, 255, 255), thick=2)

    # 4. 5 сердечек (качество воздуха AQI)
    aqi_val = data.aqi if getattr(data, "aqi", None) is not None else 25
    hearts = 5 if aqi_val <= 35 else (4 if aqi_val <= 55 else (3 if aqi_val <= 80 else 2))
    for i in range(5):
        _draw_heart(d, 5 + i * 8, 73, filled=(i < hearts))

    # 5. Шкала СВЕТОВОГО ДНЯ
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

    # 6. 6-слотовый хотбар Minecraft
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

    # Поверхностный HUD слой (температура + правая карточка инфографики), рисуется поверх облаков!
    hud = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hud)
    hd.rounded_rectangle((154, 26, 235, 86), radius=5, fill=(10, 18, 36, 220), outline=(74, 126, 188, 255), width=1)
    _px(hd, 80, 17, (86, 206, 255, 255), 4, 1)
    _px(hd, 79, 19, (86, 206, 255, 255), 5, 1)
    _px(hd, 80, 21, (56, 168, 232, 255), 3, 1)
    _draw_pixel_text(hd, 174, 34, f"{data.wind_ms:.1f}", scale=2, fill=(242, 248, 255, 255))
    _px(hd, 81, 26, (56, 189, 248, 255), 1, 1)
    _px(hd, 80, 27, (56, 189, 248, 255), 3, 3)
    _px(hd, 81, 28, (176, 238, 255, 255), 1, 1)
    _draw_pixel_text(hd, 174, 52, f"{int(data.humidity)}%", scale=2, fill=(156, 224, 255, 255))
    aqi_c = (74, 222, 128, 255) if aqi_val <= 40 else ((250, 204, 21, 255) if aqi_val <= 70 else (248, 113, 113, 255))
    _px(hd, 80, 35, aqi_c, 3, 2)
    _px(hd, 79, 37, aqi_c, 3, 2)
    _draw_pixel_text(hd, 174, 70, f"{int(aqi_val)}", scale=2, fill=aqi_c)
    hd.text((210, 71), "AQI", font=f_sm, fill=(148, 176, 208, 255))

    t_int = int(round(data.temp_c))
    f_int = int(round(data.feels_like_c))
    t_str = f"{t_int:+d}°" if t_int != 0 else "0°"
    t_scale = 4 if len(t_str) >= 4 else 5
    _draw_pixel_text(hd, 10, 32, t_str, scale=t_scale, fill=(255, 255, 255, 255))
    _text_out(hd, (10, 74), tr(lg, "w_feels"), f_sm, (196, 222, 248, 255), thick=1)
    _draw_pixel_text(hd, 50, 74, f"{f_int:+d}°" if f_int != 0 else "0°", scale=2, fill=(232, 244, 255, 255))

    # 7. 12 МАТЕМАТИЧЕСКИ БЕСШОВНЫХ КАДРОВ (H_SPAN=60, W_SPAN=120 — все шаги точно делят H_SPAN/W_SPAN на 12!)
    frames: list[Image.Image] = []
    # 12 частиц со строго равномерным покрытием, чтобы при шаге 5 или 10 px/кадр цикл был 100% невидимым
    particles = [
        (8, 2), (24, 14), (40, 26), (56, 38), (72, 50), (88, 8),
        (16, 32), (32, 44), (48, 56), (64, 18), (80, 30), (102, 46),
    ]
    for fi in range(N_FRAMES):
        t = fi / N_FRAMES * math.tau
        fr = base.copy()
        if biome == "storm" and fi in (2, 8):
            flash = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
            ImageDraw.Draw(flash).rectangle((0, 24, SIZE, 146), fill=(182, 198, 255, 48))
            fr = Image.alpha_composite(fr, flash)
        fd = ImageDraw.Draw(fr)

        # В грозу ели плавно качаются по синусоиде (период 12 -> без рывка!)
        if biome == "storm":
            sway = int(round(math.sin(t)))
            for tx, tt in ((7, 7), (18, 6), (29, 7), (41, 5), (82, 6), (114, 6)):
                _draw_spruce(fd, tx, ground_y, tt, snowy=False, is_day=is_day, sway=sway)

        # Солнце / луна + звёзды (период 3 и 4 — точно делят 12!)
        if is_day and biome in ("plains", "desert", "autumn"):
            pulse = 1 if math.sin(t) > 0.25 else 0
            _px(fd, 60 - pulse, 14 - pulse, (255, 232, 118, 85), 10 + pulse * 2, 10 + pulse * 2)
            _px(fd, 62, 16, (255, 224, 68, 255), 6, 6)
            _px(fd, 63, 17, (255, 248, 178, 255), 4, 4)
        elif not is_day:
            _px(fd, 60, 16, (238, 244, 255, 255), 6, 6)
            _px(fd, 61, 17, (198, 212, 236, 255), 2, 2)
            _px(fd, 63, 19, (184, 198, 224, 255), 2, 2)
            for k, (sx, sy) in enumerate(((22, 16), (48, 24), (54, 14), (72, 26), (38, 46), (66, 42))):
                col_s = (255, 252, 215, 255) if (fi + k * 2) % 4 == 0 else (128, 156, 206, 200)
                _px(fd, sx, sy, col_s, 1, 1)

        # Бесконечно плывущие облака: 2 облака с шагом 60 px, двигаются по +5 px/кадр -> за 12 кадров ровно +60 px = 0 стыка!
        if biome != "desert":
            dark = biome in ("storm", "swamp")
            cl_hi = (176, 190, 214, 255) if dark else (246, 250, 255, 255)
            cl_sh = (94, 108, 134, 255) if dark else (164, 184, 214, 255)
            for c_off in (0, 60):
                gx_c = (c_off + fi * 5) % 120 - 12
                _px(fd, gx_c + 1, 31, cl_sh, 14, 2)
                _px(fd, gx_c, 28, cl_hi, 16, 3)
                _px(fd, gx_c + 3, 26, cl_hi, 9, 2)

        _draw_cabin(fd, ox=92, by=ground_y, biome=biome, is_day=is_day, fi=fi)
        _draw_mob_seamless(fd, biome, is_day, ground_y, fi)

        # Накладываем чёткий HUD поверх проплывающих облаков!
        fr = Image.alpha_composite(fr, hud)
        fd = ImageDraw.Draw(fr)

        # Идеально бесшовные погодные частицы (H_SPAN = 60, dy = 5 или 10 -> 12*5=60, 12*10=120!)
        if biome == "snowy_taiga":
            for k, (px0, py0) in enumerate(particles):
                dy = 5 if k % 2 == 0 else 10  # 2 слоя глубины, оба идеально зациклены на 12 кадрах!
                fy = 13 + (py0 + fi * dy) % 60
                fx = (px0 + int(round(math.sin(t + k) * 2))) % 116
                if fx >= 75 and fy <= 44:
                    continue
                if k % 3 == 0:
                    _px(fd, fx - 1, fy, (244, 250, 255, 255), 3, 1)
                    _px(fd, fx, fy - 1, (244, 250, 255, 255), 1, 3)
                else:
                    _px(fd, fx, fy, (196, 232, 255, 255), 1, 1)
        elif biome in ("swamp", "storm"):
            for k, (px0, py0) in enumerate(particles):
                ry = 13 + (py0 + fi * 10) % 60
                rx = (px0 - fi * 5) % 120
                if rx >= 75 and ry <= 44:
                    continue
                fd.line((rx * P, ry * P, (rx - 1) * P, (ry + 3) * P), fill=(86, 206, 255, 235), width=2)
            for k, sx0 in enumerate((18, 48, 98)):
                if (fi + k) % 3 == 0:
                    _px(fd, sx0 + (fi % 4) * 2, ground_y - 1, (164, 232, 255, 220), 1, 1)
            if biome == "storm":
                if fi == 1:
                    fd.line((124, 62, 118, 92, 126, 92, 120, 116), fill=(255, 246, 178, 165), width=2)
                elif fi == 2:
                    bolt = [(126, 62), (116, 90), (126, 90), (116, 128), (138, 84), (128, 84)]
                    fd.polygon(bolt, fill=(255, 242, 92, 255))
                    fd.line((124, 92, 138, 112), fill=(255, 250, 178, 255), width=2)
                elif fi == 7:
                    fd.line((74, 64, 70, 88, 76, 88, 70, 112), fill=(255, 246, 178, 165), width=2)
                elif fi == 8:
                    bolt2 = [(76, 64), (68, 88), (76, 88), (68, 118), (86, 82), (78, 82)]
                    fd.polygon(bolt2, fill=(255, 248, 132, 255))
        elif biome == "autumn":
            lcols = [(238, 124, 34, 255), (250, 198, 44, 255), (206, 74, 32, 255)]
            for k, (px0, py0) in enumerate(particles[:9]):
                ly = 13 + (py0 + fi * 5) % 60
                lx = (px0 + fi * 10 + int(round(math.sin(t + k) * 2))) % 120
                if lx >= 75 and ly <= 44:
                    continue
                _px(fd, lx, ly, lcols[k % 3], 2 if (fi + k) % 2 == 0 else 1, 1)
        elif biome == "desert":
            for k, (px0, py0) in enumerate(particles[:9]):
                sy = 26 + (py0 % 44)
                sx = (px0 + fi * 10) % 120
                if sx >= 75 and sy <= 44:
                    continue
                _px(fd, sx, sy, (248, 224, 152, 210), 2, 1)

        frames.append(fr.convert("RGB"))

    return _encode_frames(frames, [150] * N_FRAMES, encode_gif_fn=encode_gif_fn, colors=96)


# -------------------- ЭКРАН 2: WINDY-СТИЛЬ БЕСШОВНЫЙ РАДАР + ПОТОКИ ВЕТРА --------------------

def _fetch_windy_basemap(lat: float, lon: float, zoom: int = 9) -> Image.Image:
    """Скачивает и кэширует реальную рельефно-картографическую карту, точно центрированную на (lat, lon)."""
    n = 2 ** zoom
    x_exact = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    y_exact = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    xtile, ytile = int(x_exact), int(y_exact)
    fx, fy = x_exact - xtile, y_exact - ytile
    # Подбираем 2×2 квадрат тайлов так, чтобы (lat, lon) оказался ровно в центре 240×240!
    x0_t = xtile - (1 if fx < 0.5 else 0)
    y0_t = ytile - (1 if fy < 0.5 else 0)
    key = ("windy_c", zoom, x0_t, y0_t)
    if key in _MAP_TILE_CACHE:
        return _MAP_TILE_CACHE[key]

    s = requests.Session()
    s.trust_env = False
    for tmpl in (
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/tile/{z}/{y}/{x}",
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
    ):
        try:
            canvas = Image.new("RGB", (512, 512))
            for dx in (0, 1):
                for dy in (0, 1):
                    url = tmpl.format(z=zoom, y=y0_t + dy, x=x0_t + dx)
                    r = s.get(url, headers={"User-Agent": "SmallTV-Ultra/3.0"}, timeout=4)
                    r.raise_for_status()
                    t_im = Image.open(io.BytesIO(r.content)).convert("RGB")
                    canvas.paste(t_im, (dx * 256, dy * 256))

            cx_c = int((x_exact - x0_t) * 256)
            cy_c = int((y_exact - y0_t) * 256)
            cropped = canvas.crop((cx_c - 120, cy_c - 120, cx_c + 120, cy_c + 120))
            px = cropped.load()
            out = Image.new("RGB", (SIZE, SIZE))
            opx = out.load()
            for y in range(SIZE):
                for x in range(SIZE):
                    r0, g0, b0 = px[x, y]
                    if b0 > r0 + 10 and b0 > 140:
                        opx[x, y] = (int(r0 * 0.35), int(g0 * 0.58), int(b0 * 0.85))
                    else:
                        opx[x, y] = (int(r0 * 0.58), int(g0 * 0.70), int(b0 * 0.80))
            _MAP_TILE_CACHE[key] = out
            return out
        except Exception as exc:
            logger.debug("Windy basemap tile failed (%s): %s", tmpl, exc)

    fb = Image.new("RGB", (SIZE, SIZE), (24, 58, 92))
    _MAP_TILE_CACHE[key] = fb
    return fb


def _windy_color(val: float) -> tuple[int, int, int, int]:
    """Непрерывная цветовая шкала Windy (синий -> изумрудный зелёный -> лайм -> золотой янтарь -> оранжевый)."""
    if val < 0.24:
        return (24, 96, 168, int(max(0.0, (val - 0.08) / 0.16) * 85))
    if val < 0.46:
        t = (val - 0.24) / 0.22
        return (int(24 + 24 * t), int(122 + 54 * t), int(84 - 22 * t), int(115 + 55 * t))
    if val < 0.68:
        t = (val - 0.46) / 0.22
        return (int(48 + 166 * t), int(176 + 18 * t), int(62 - 24 * t), int(170 + 30 * t))
    t = min(1.0, (val - 0.68) / 0.32)
    return (int(214 + 34 * t), int(194 - 52 * t), int(38 - 10 * t), int(200 + 20 * t))


def _build_seamless_windy_heatmap(fi: int, intensity: float) -> Image.Image:
    """Строит 100% бесшовную непрерывную тепловую карту Windy (периодическое 2D поле на N_FRAMES=12)."""
    gw, gh = 60, 60
    phase = (fi / N_FRAMES) * math.tau
    hm = Image.new("RGBA", (gw, gh))
    px = hm.load()

    # Интенсивность плавно масштабирует силу зелёно-жёлто-янтарных зон (из реальных данных Open-Meteo!)
    gain = 0.32 + 0.72 * max(0.0, min(1.0, intensity))

    for y in range(gh):
        ny = (y / gh) * math.tau
        for x in range(gw):
            nx = (x / gw) * math.tau
            # Сумма периодических волн с точным периодом 2π по времени -> кадр 11 бесшовно перетекает в кадр 0!
            v1 = math.sin(nx * 1.0 - phase + math.cos(ny * 1.0 + 0.6))
            v2 = math.cos(ny * 2.0 + nx * 1.0 - phase) * 0.55
            v3 = math.sin(nx * 2.0 - ny * 1.0 + phase) * 0.35
            raw = (v1 + v2 + v3 + 1.9) / 3.8  # 0..1
            val = max(0.0, min(1.0, (raw ** 1.15) * gain))
            px[x, y] = _windy_color(val)

    return hm.resize((SIZE, SIZE), Image.Resampling.BICUBIC)


def _draw_seamless_wind_streamlines(fi: int, wind_ms: float) -> Image.Image:
    """Рисует фирменные белые потоки ветра Windy.com — 100% бесшовный 12-кадровый цикл!"""
    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    streak_len = max(7.0, min(16.0, 6.0 + wind_ms * 1.1))

    # 36 равномерно распределённых частиц с индивидуальной фазой (0..1), сдвигаемой ровно на 1/12 за кадр!
    for i in range(36):
        col = i % 6
        row = i // 6
        bx = 16 + col * 40 + (12 if row % 2 else 0)
        by = 34 + row * 32 + ((col * 7) % 13)

        # Периодическая фаза p in [0, 1): при fi = 12 возвращается в точное исходное значение!
        p = ((i * 0.273) + fi / N_FRAMES) % 1.0
        # Плавное появление и затухание (sin(pi * p) = 0 на краях -> 0 скачков!)
        alpha = int(math.sin(p * math.pi) * 225)
        if alpha < 18:
            continue

        # Изогнутое направление ветра (юго-запад -> северо-восток с лёгким изгибом)
        ang = -0.58 + math.sin(bx * 0.025 + by * 0.02) * 0.32
        dist = (p - 0.5) * 34.0
        hx = bx + math.cos(ang) * dist
        hy = by + math.sin(ang) * dist
        tx = hx - math.cos(ang) * streak_len
        ty = hy - math.sin(ang) * streak_len

        d.line((tx, ty, hx, hy), fill=(255, 255, 255, alpha), width=2)
        d.ellipse((hx - 1, hy - 1, hx + 1, hy + 1), fill=(255, 255, 255, min(255, alpha + 30)))

    return layer


def render_radar_gif(data, ui_lang: str = "ru", encode_gif_fn=None) -> bytes:
    """12-кадровый бесшовный полноэкранный радар в стиле Windy.com (карта + плавная тепловая карта + потоки ветра)."""
    lg = ui_lang if ui_lang in ("ru", "en", "zh") else "ru"
    is_cjk = lg == "zh"
    f_city = _load_font(13, bold=True, cjk=is_cjk)
    f_sm = _load_font(10, bold=True, cjk=is_cjk)

    lat = float(getattr(data, "lat", 55.0084))
    lon = float(getattr(data, "lon", 82.9357))
    probs = (getattr(data, "next_hours_prob", None) or [0] * 6)[:6]
    max_p = max(probs) if probs else 0
    precip_mm = float(getattr(data, "precipitation_mm", 0.0))
    wind_ms = float(getattr(data, "wind_ms", 3.5))
    temp_int = int(round(float(getattr(data, "temp_c", 0.0))))

    basemap = _fetch_windy_basemap(lat, lon, zoom=9).convert("RGBA")
    intensity = max(max_p / 100.0, min(1.0, precip_mm / 2.5))

    # Верхний и нижний аккуратный HUD (в единой дизайн-системе SmallTV Studio)
    hud = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hud)

    # Тонкая верхняя полоса с городом, температурой и тегом WINDY / РАДАР
    hd.rectangle((0, 0, SIZE, 26), fill=(6, 12, 24, 185))
    hd.line((0, 26, SIZE, 26), fill=(86, 178, 242, 120), width=1)
    _px(hd, 4, 4, (226, 244, 255, 255), 3, 4)
    _px(hd, 5, 5, (14, 28, 52, 255), 1, 1)
    _px(hd, 5, 8, (226, 244, 255, 255), 1, 2)
    _text_out(hd, (19, 6), str(data.city)[:12], f_city, (248, 252, 255, 255), thick=1)

    hd.rounded_rectangle((176, 4, 234, 22), radius=4, fill=(14, 34, 62, 225), outline=(74, 186, 248, 220), width=1)
    _text_out(hd, (205, 7), tr(lg, "w_radar")[:6], f_sm, (176, 236, 255, 255), thick=1, anchor="ma")

    # Метка города прямо в центре карты (как «Афины 5» на Windy!)
    cx, cy = SIZE // 2, SIZE // 2 + 4
    hd.ellipse((cx - 4, cy - 4, cx + 4, cy + 4), fill=(255, 255, 255, 245), outline=(10, 24, 46, 255), width=2)
    _text_out(hd, (cx, cy - 19), str(data.city)[:12], f_sm, (255, 255, 255, 255), outline=(8, 14, 26, 255), thick=2, anchor="ma")
    t_badge = f"{temp_int:+d}°" if temp_int != 0 else "0°"
    _draw_pixel_text(hd, cx, cy + 8, t_badge, scale=2, fill=(255, 248, 200, 255), outline=(8, 14, 26, 255), align="center")

    # Нижняя панель Windy: цветовая шкала + % осадков + ветер м/с
    hd.rectangle((0, 204, SIZE, SIZE), fill=(6, 12, 24, 195))
    hd.line((0, 204, SIZE, 204), fill=(86, 178, 242, 110), width=1)
    # Непрерывная полоска легенды Windy (синий -> зелёный -> жёлтый -> оранжевый)
    for lx in range(8, 92):
        frac = (lx - 8) / 84.0
        col = _windy_color(0.18 + frac * 0.82)
        hd.line((lx, 211, lx, 217), fill=(col[0], col[1], col[2], 255))
    hd.rectangle((8, 211, 92, 217), outline=(180, 210, 236, 160), width=1)
    mm_lbl = f"{precip_mm:.1f} мм/ч" if precip_mm > 0 else tr(lg, "w_dry")
    _text_out(hd, (8, 222), mm_lbl, f_sm, (196, 226, 248, 255), thick=1)

    # Пиксельный % осадков и ветер справа внизу
    _draw_pixel_text(hd, 162, 212, f"{max_p}%", scale=2, fill=(138, 236, 255, 255), outline=(6, 10, 20, 255), align="right")
    _draw_pixel_text(hd, 216, 212, f"{wind_ms:.1f}", scale=2, fill=(248, 252, 255, 255), outline=(6, 10, 20, 255), align="right")
    hd.text((219, 216), tr(lg, "w_wind"), font=f_sm, fill=(148, 192, 226, 255))

    frames: list[Image.Image] = []
    for fi in range(N_FRAMES):
        hm = _build_seamless_windy_heatmap(fi, intensity)
        wind_layer = _draw_seamless_wind_streamlines(fi, wind_ms)
        fr = Image.alpha_composite(basemap, hm)
        fr = Image.alpha_composite(fr, wind_layer)
        fr = Image.alpha_composite(fr, hud)
        frames.append(fr.convert("RGB"))

    return _encode_frames(frames, [145] * N_FRAMES, encode_gif_fn=encode_gif_fn, colors=128)
