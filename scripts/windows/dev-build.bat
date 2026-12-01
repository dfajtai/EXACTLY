@echo off
rem Fast build for development: a folder instead of one exe, no link-time
rem optimization. Not for releases; use build.bat for dist\exactly.exe.
rem Result: dist-dev\exactly.dist\exactly.exe
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    goto end
)

rem Bake the commit id into the build (skipped if git is not installed).
for /f %%i in ('git rev-parse --short HEAD 2^>nul') do >exactly\_build.py echo COMMIT = "%%i"

set /p VERSION=<VERSION
".venv\Scripts\python.exe" -m nuitka --standalone --lto=no --assume-yes-for-downloads --enable-plugin=tk-inter ^
    --product-name=EXACTLY --product-version=%VERSION% --file-version=%VERSION% ^
    --file-description="EXACTLY - Excel change tracking (dev build)" ^
    --output-dir=dist-dev --output-filename=exactly.exe exactly
if errorlevel 1 (
    echo.
    echo Build failed.
    goto end
)

echo.
echo Built: dist-dev\exactly.dist\exactly.exe
echo Check it with: scripts\windows\smoke_test.bat dist-dev\exactly.dist\exactly.exe
set "NOPAUSE=1"
call "%~dp0shortcut.bat" "dist-dev\exactly.dist\exactly.exe"
set "NOPAUSE="

:end
echo.
set /p "=Press Enter to exit..."
