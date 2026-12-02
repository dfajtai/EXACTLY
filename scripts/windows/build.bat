@echo off
rem Build with Nuitka (needs install.bat and a C compiler; Nuitka offers to download
rem MinGW64 on first use):
rem   dist\exactly.exe      the command line program (has a console; for scripts)
rem   dist\exactly-gui.exe  the window, started WITHOUT a console window
rem Usage: scripts\windows\build.bat [cli|gui]     (default: both; each build takes a while)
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
set "COMMON=--onefile --assume-yes-for-downloads --enable-plugin=tk-inter --windows-icon-from-ico=assets\exactly.ico --product-name=EXACTLY --product-version=%VERSION% --file-version=%VERSION% --output-dir=dist"

if not "%WHAT%"=="gui" (
    echo Building dist\exactly.exe ...
    ".venv\Scripts\python.exe" -m nuitka %COMMON% --file-description="EXACTLY - Excel change tracking" --output-filename=exactly.exe exactly
    if errorlevel 1 goto failed
)
if not "%WHAT%"=="cli" (
    echo Building dist\exactly-gui.exe, without a console window ...
    ".venv\Scripts\python.exe" -m nuitka %COMMON% --windows-console-mode=disable --file-description="EXACTLY - Excel change tracking (window)" --output-filename=exactly-gui.exe exactly_gui.py
    if errorlevel 1 goto failed
)

echo.
if not "%WHAT%"=="gui" echo Built: dist\exactly.exe   (check it with scripts\windows\smoke_test.bat)
if not "%WHAT%"=="cli" (
    echo Built: dist\exactly-gui.exe   (starts without a console window^)
    set "NOPAUSE=1"
    call "%~dp0shortcut.bat" "dist\exactly-gui.exe"
    set "NOPAUSE="
)
goto end

:failed
echo.
echo Build failed.

:end
echo.
set /p "=Press Enter to exit..."
