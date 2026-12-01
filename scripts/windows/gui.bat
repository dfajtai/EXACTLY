@echo off
rem Start the graphical interface: the built dist\exactly.exe if there is one,
rem otherwise from source with the virtual environment.
rem Usage: scripts\windows\gui.bat [workbook.xlsx] [--project FILE]
cd /d "%~dp0..\..\"

if exist "dist\exactly.exe" (
    "dist\exactly.exe" gui %*
    goto done
)
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -m exactly gui %*
    goto done
)
echo Neither dist\exactly.exe nor .venv found. Run build.bat or install.bat first.
set "CODE=1"
goto end

:done
set "CODE=%errorlevel%"
:end
rem Keep the window open only if something went wrong, so the message can be read.
if not "%CODE%"=="0" (
    echo.
    set /p "=Press Enter to exit..."
)
