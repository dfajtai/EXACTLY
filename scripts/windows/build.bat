@echo off
rem Build dist\exactly.exe with Nuitka (needs install.bat and a C compiler;
rem Nuitka offers to download MinGW64 on first use).
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    goto end
)

rem Bake the commit id into the build (skipped if git is not installed).
for /f %%i in ('git rev-parse --short HEAD 2^>nul') do >exactly\_build.py echo COMMIT = "%%i"

set /p VERSION=<VERSION
".venv\Scripts\python.exe" -m nuitka --onefile --assume-yes-for-downloads --enable-plugin=tk-inter ^
    --windows-icon-from-ico=assets\exactly.ico ^
    --product-name=EXACTLY --product-version=%VERSION% --file-version=%VERSION% ^
    --file-description="EXACTLY - Excel change tracking" ^
    --output-dir=dist --output-filename=exactly.exe exactly
if errorlevel 1 (
    echo.
    echo Build failed.
    goto end
)

echo.
echo Built: dist\exactly.exe
echo Check it with scripts\windows\smoke_test.bat (also on the target machine).
set "NOPAUSE=1"
call "%~dp0shortcut.bat" "dist\exactly.exe"
set "NOPAUSE="

:end
echo.
set /p "=Press Enter to exit..."
