@echo off
rem Run EXACTLY from the virtual environment created by install.bat.
rem Usage: scripts\windows\run.bat snapshot data.xlsx --key ID   (all arguments are passed on)
rem Without arguments (e.g. double-clicked) the window waits for Enter at the end.
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    set "code=1"
    goto end
)

".venv\Scripts\python.exe" -m exactly %*
set "code=%ERRORLEVEL%"

:end
if "%~1"=="" (
    echo.
    set /p "=Press Enter to exit..."
)
exit /b %code%
