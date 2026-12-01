@echo off
rem Copy the project to a local disk, for building when the sources live on a
rem network drive (builds are very slow there, and Defender cannot exclude it).
rem Usage: scripts\windows\local-copy.bat [target folder]   (default C:\EXACTLY)
rem Run it again after changing the sources; only changed files are copied, and
rem the .venv and the Nuitka caches in the target stay.
setlocal
set "SOURCE=%~dp0..\..\"
set "TARGET=%~1"
if "%TARGET%"=="" set "TARGET=C:\EXACTLY"

robocopy "%SOURCE%." "%TARGET%" /E /XD .venv dist dist-dev .mypy_cache .pytest_cache .ruff_cache __pycache__ *.build *.dist *.onefile-build /NFL /NDL /NJH
rem robocopy: 0-7 means success (8 and above are errors).
if errorlevel 8 (
    echo.
    echo Copy failed.
    goto end
)

echo.
echo Copied to %TARGET%
echo Next, in that folder: scripts\windows\install.bat (once), then build.bat or dev-build.bat.

:end
echo.
set /p "=Press Enter to exit..."
