@echo off
rem Start the graphical interface WITHOUT a console window: dist\exactly-gui.exe, else the
rem dev build, else from source with pythonw.exe (the virtual environment).
rem Usage: scripts\windows\gui.bat [workbook.xlsx] [--project FILE]
rem Double-click scripts\windows\run-gui.vbs (source) or EXACTLY GUI.lnk to avoid even
rem the brief window of this batch file.
cd /d "%~dp0..\..\"

if exist "dist\exactly-gui.exe" (
    start "" "dist\exactly-gui.exe" %*
    exit /b 0
)
if exist "dist-dev\exactly_gui.dist\exactly-gui.exe" (
    start "" "dist-dev\exactly_gui.dist\exactly-gui.exe" %*
    exit /b 0
)
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m exactly.gui_entry %*
    exit /b 0
)
echo Neither dist\exactly-gui.exe nor .venv found. Run build.bat or install.bat first.
echo.
set /p "=Press Enter to exit..."
exit /b 1
