@echo off
rem Create a virtual environment and install the dependencies (build/dev machine).
rem Needs Python 3.8 (the last version that runs on Windows 7).
cd /d "%~dp0..\..\"

py -3.8 -m venv .venv
if errorlevel 1 (
    echo Python 3.8 was not found. Install it from python.org and try again.
    goto end
)

call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
if errorlevel 1 goto failed
python -m pip install -r requirements-dev.txt
if errorlevel 1 goto failed

git config core.hooksPath scripts/hooks >nul 2>&1

echo.
echo Done. Activate with:  .venv\Scripts\activate
echo Run with:             scripts\windows\run.bat --help
goto end

:failed
echo.
echo Installation failed.

:end
echo.
set /p "=Press Enter to exit..."
