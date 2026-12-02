@echo off
rem Start the graphical interface from source (no build needed) WITHOUT a console window:
rem uses pythonw.exe of the virtual environment created by install.bat.
rem Usage: scripts\windows\run-gui.bat [workbook.xlsx] [--project FILE]
rem Problems are shown in a message box. For a console with the details, use
rem   scripts\windows\run.bat gui -vv
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\pythonw.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    echo.
    set /p "=Press Enter to exit..."
    exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" -m exactly.gui_entry %*
exit /b 0
