@echo off
rem Make two large sample workbooks (the second is a realistic next version) and
rem open the GUI, to try it with big tables. Needs install.bat to have been run.
rem Usage: scripts\windows\try-big.bat [ROWS]     (default 50000; 100000 takes minutes)
cd /d "%~dp0..\..\"

set "ROWS=%~1"
if "%ROWS%"=="" set "ROWS=50000"
set "CODE=0"

if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Run scripts\windows\install.bat first.
    set "CODE=1"
    goto end
)
if not exist "big-sample" mkdir "big-sample"

echo Writing %ROWS% rows, file 1 of 2 (this takes a while)...
".venv\Scripts\python.exe" scripts\make_big_sample.py %ROWS% big-sample\big_1.xlsx
if errorlevel 1 goto failed
echo Writing %ROWS% rows, file 2 of 2 (about 1 %% of rows changed)...
".venv\Scripts\python.exe" scripts\make_big_sample.py %ROWS% big-sample\big_2.xlsx mutate
if errorlevel 1 goto failed

echo.
echo Files are in the big-sample folder. In the window: Add versions... and choose both.
echo Note how long storing and comparing take, and whether the window stays alive.
call "%~dp0run-gui.bat"
goto done

:failed
echo Could not write the sample files.
set "CODE=1"

:end
echo.
set /p "=Press Enter to exit..."

:done
