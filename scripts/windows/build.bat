@echo off
rem Build dist\exactly.exe with Nuitka (needs install.bat and a C compiler;
rem Nuitka offers to download MinGW64 on first use).
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    goto end
)

".venv\Scripts\python.exe" -m nuitka --onefile --assume-yes-for-downloads --output-dir=dist --output-filename=exactly.exe exactly
if errorlevel 1 (
    echo.
    echo Build failed.
    goto end
)

echo.
echo Built: dist\exactly.exe

:end
echo.
set /p "=Press Enter to exit..."
