@echo off
chcp 65001 >nul
cd /d "%~dp0"

set "PY="

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 (
    set "PY=python"
    goto :found_py
)

py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 (
    set "PY=py -3"
    goto :found_py
)

for %%V in (Python313 Python312 Python311 Python310) do (
    if exist "%LOCALAPPDATA%\Programs\Python\%%V\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\%%V\python.exe"
        goto :found_py
    )
)

echo [!] Python 3.10+ не найден.
echo Установите его командой: winget install Python.Python.3.12
pause
exit /b 1

:found_py
if exist ".venv\Scripts\python.exe" goto :run_app

echo [*] Создаю виртуальное окружение...
"%PY%" -m venv .venv >nul 2>nul
if errorlevel 1 (
    %PY% -m venv .venv
)
if errorlevel 1 (
    echo [!] Не удалось создать виртуальное окружение.
    pause
    exit /b 1
)

echo [*] Устанавливаю зависимости (Pillow, requests)...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [!] Ошибка установки библиотек.
    pause
    exit /b 1
)

:run_app
echo [*] Запускаю SmallTV-Ultra: новости, MOEX, тамагочи и веб-пульт (http://127.0.0.1:8000)...
if "%~1"=="" (
    ".venv\Scripts\python.exe" main.py --open
) else (
    ".venv\Scripts\python.exe" main.py %*
)
pause
