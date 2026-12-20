"""Генерирует иконку assets/app_icon.ico для Windows-релиза SmallTV-News.exe."""

from pathlib import Path
from desktop_app import build_tray_image

OUT = Path(__file__).parent / "assets" / "app_icon.ico"
OUT.parent.mkdir(parents=True, exist_ok=True)
img = build_tray_image(256)
img.save(OUT, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("Saved", OUT)
