@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [!] Сначала запустите run.bat, чтобы создать .venv и установить зависимости.
    pause
    exit /b 1
)

echo [*] Проверяю PyInstaller...
".venv\Scripts\python.exe" -m PyInstaller --version >nul 2>nul
if errorlevel 1 (
    ".venv\Scripts\python.exe" -m pip install pyinstaller
)

echo [*] Генерирую иконку приложения...
".venv\Scripts\python.exe" make_icon.py

echo [*] Собираю релиз dist\SmallTV-News.exe ...
".venv\Scripts\python.exe" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --name "SmallTV-News" ^
    --icon "assets\app_icon.ico" ^
    --collect-all webview ^
    --hidden-import pystray._win32 ^
    --hidden-import weather_mc ^
    --hidden-import PIL._tkinter_finder ^
    desktop_app.py

if errorlevel 1 (
    echo [!] Ошибка сборки.
    pause
    exit /b 1
)

echo.
echo [OK] Релиз готов: dist\SmallTV-News.exe
pause
