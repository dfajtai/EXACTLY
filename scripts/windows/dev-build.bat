@echo off
rem Fast build for development: folders instead of one exe, no link-time
rem optimization. Not for releases; use build.bat for dist\exactly.exe.
rem Result: dist-dev\exactly.dist\exactly.exe      (command line, has a console)
rem         dist-dev\exactly_gui.dist\exactly-gui.exe   (window, no console window)
rem Usage: scripts\windows\dev-build.bat [cli|gui]     (default: both)
cd /d "%~dp0..\..\"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    goto end
)

rem Bake the commit id into the build (skipped if git is not installed).
for /f %%i in ('git rev-parse --short HEAD 2^>nul') do >exactly\_build.py echo COMMIT = "%%i"

set /p VERSION=<VERSION
set "WHAT=%~1"
if "%WHAT%"=="" set "WHAT=both"
set "COMMON=--standalone --lto=no --assume-yes-for-downloads --enable-plugin=tk-inter --windows-icon-from-ico=assets\exactly.ico --product-name=EXACTLY --product-version=%VERSION% --file-version=%VERSION% --output-dir=dist-dev"

if not "%WHAT%"=="gui" (
    echo Building dist-dev\exactly.dist\exactly.exe ...
    ".venv\Scripts\python.exe" -m nuitka %COMMON% --file-description="EXACTLY - Excel change tracking (dev build)" --output-filename=exactly.exe exactly
    if errorlevel 1 goto failed
)
if not "%WHAT%"=="cli" (
    echo Building dist-dev\exactly_gui.dist\exactly-gui.exe, without a console window ...
    ".venv\Scripts\python.exe" -m nuitka %COMMON% --windows-console-mode=disable --file-description="EXACTLY - Excel change tracking (dev build, window)" --output-filename=exactly-gui.exe exactly_gui.py
    if errorlevel 1 goto failed
)

echo.
if not "%WHAT%"=="gui" echo Built: dist-dev\exactly.dist\exactly.exe   (check it with scripts\windows\smoke_test.bat)
if not "%WHAT%"=="cli" (
    echo Built: dist-dev\exactly_gui.dist\exactly-gui.exe
    set "NOPAUSE=1"
    call "%~dp0shortcut.bat" "dist-dev\exactly_gui.dist\exactly-gui.exe"
    set "NOPAUSE="
)
goto end

:failed
echo.
echo Build failed.

:end
echo.
set /p "=Press Enter to exit..."
