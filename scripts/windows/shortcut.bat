@echo off
rem Create "EXACTLY GUI.lnk" in the project folder: double-click to open the GUI.
rem Copy or move the shortcut to the desktop if you like.
rem Usage: scripts\windows\shortcut.bat [path\to\exactly-gui.exe]   (default dist\exactly-gui.exe)
rem The window program has no console, so the shortcut opens no black window.
setlocal
cd /d "%~dp0..\..\"

set "EXE=%~1"
if "%EXE%"=="" set "EXE=dist\exactly-gui.exe"
if "%~1"=="" if not exist "%EXE%" set "EXE=dist-dev\exactly_gui.dist\exactly-gui.exe"
if not exist "%EXE%" (
    echo %EXE% not found. Run build.bat first.
    goto end
)
for %%i in ("%EXE%") do set "EXE=%%~fi"

set "VBS=%TEMP%\exactly-shortcut.vbs"
>"%VBS%" echo Set s = CreateObject("WScript.Shell").CreateShortcut("%CD%\EXACTLY GUI.lnk")
>>"%VBS%" echo s.TargetPath = "%EXE%"
>>"%VBS%" echo s.WorkingDirectory = "%CD%"
>>"%VBS%" echo s.IconLocation = "%CD%\assets\exactly.ico"
>>"%VBS%" echo s.Description = "EXACTLY - Excel change tracking"
>>"%VBS%" echo s.Save
cscript //nologo "%VBS%"
del "%VBS%" >nul 2>&1
if exist "EXACTLY GUI.lnk" (echo Created "%CD%\EXACTLY GUI.lnk") else (echo Could not create the shortcut.)

:end
if not defined NOPAUSE (
    echo.
    set /p "=Press Enter to exit..."
)
