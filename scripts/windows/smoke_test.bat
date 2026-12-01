@echo off
setlocal
rem End-to-end check of a built executable with the sample files.
rem Usage: scripts\windows\smoke_test.bat [path\to\exactly.exe]
rem Without an argument it tests dist\exactly.exe, else the dev build.
rem Run it on the target machine (for example Windows 7 SP1) after build.bat.
cd /d "%~dp0..\..\"

set "EXE=%~1"
if "%EXE%"=="" set "EXE=dist\exactly.exe"
if "%~1"=="" if not exist "%EXE%" set "EXE=dist-dev\exactly.dist\exactly.exe"
if not exist "%EXE%" (
    echo %EXE% not found. Run scripts\windows\build.bat or dev-build.bat first.
    goto end
)
for %%i in ("%EXE%") do set "EXE=%%~fi"

set "WORK=%TEMP%\exactly-smoke-%RANDOM%"
mkdir "%WORK%"
copy /y "sample\hr_2024-01.xlsx" "%WORK%" >nul
copy /y "sample\hr_2024-02.xlsx" "%WORK%" >nul
copy /y "sample\hr.definition.json" "%WORK%" >nul
set "DB=%WORK%\p.exactly"
set "CAT=%WORK%\catalog.db"
set "FAILED=0"

call :run version 0 --version
call :run define 0 define "%WORK%\hr_2024-01.xlsx" --output "%WORK%\suggested.json"
call :run snapshot-1 0 snapshot "%WORK%\hr_2024-01.xlsx" --definition "%WORK%\hr.definition.json" --db "%DB%"
call :run snapshot-2 0 snapshot "%WORK%\hr_2024-02.xlsx" --definition "%WORK%\hr.definition.json" --db "%DB%"
call :run snapshot-repeat 2 snapshot "%WORK%\hr_2024-02.xlsx" --definition "%WORK%\hr.definition.json" --db "%DB%"
call :run log 0 log --db "%DB%"
call :run diff-differences 1 diff 1 2 --db "%DB%" --exit-code
call :run diff-html 0 diff 1 2 --db "%DB%" --output "%WORK%\report.html"
call :run export-definition 0 export-definition "%WORK%\exported.json" --db "%DB%"
call :run compact 0 compact --db "%DB%"
call :run catalog-add 0 catalog add "%WORK%\hr_2024-01.xlsx" --project "%WORK%\c.exactly" --definition "%WORK%\hr.definition.json" --catalog "%CAT%"
call :run update 0 update --all --catalog "%CAT%"
call :run update-again 0 update --all --catalog "%CAT%"
call :run compare 0 compare --all --output-dir "%WORK%\reports" --catalog "%CAT%"
>"%DB%.lock" echo {"pid":1,"host":"other"}
call :run locked-project 5 compact --db "%DB%"
del "%DB%.lock" >nul 2>&1
if not exist "%WORK%\report.html" (
    echo FAIL  report.html was not written
    set "FAILED=1"
)

echo.
if "%FAILED%"=="0" (echo All smoke tests passed.) else (echo Smoke test FAILED.)
rd /s /q "%WORK%" >nul 2>&1
goto end

:run
rem :run NAME EXPECTED_EXIT_CODE ARGUMENTS...   (NAME must not contain spaces)
set "STEP=%~1"
set "EXPECTED=%~2"
set "ARGS="
for /f "tokens=1,2,* delims= " %%a in ("%*") do set "ARGS=%%c"
"%EXE%" %ARGS% >"%WORK%\out.txt" 2>&1
set "CODE=%errorlevel%"
if "%CODE%"=="%EXPECTED%" (
    echo ok    %STEP%
) else (
    echo FAIL  %STEP% ^(exit %CODE%, expected %EXPECTED%^)
    type "%WORK%\out.txt"
    set "FAILED=1"
)
exit /b 0

:end
echo.
set /p "=Press Enter to exit..."
