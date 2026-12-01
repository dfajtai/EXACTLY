@echo off
rem Start the graphical interface from source (no build needed): uses the
rem virtual environment created by install.bat, never dist\exactly.exe.
rem Usage: scripts\windows\run-gui.bat [workbook.xlsx] [--project FILE]
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    set "CODE=1"
    goto end
)

".venv\Scripts\python.exe" -m exactly gui %*
set "CODE=%errorlevel%"

:end
rem Keep the window open only if something went wrong, so the message can be read.
if not "%CODE%"=="0" (
    echo.
    set /p "=Press Enter to exit..."
)
