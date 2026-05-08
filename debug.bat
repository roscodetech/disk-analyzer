@echo off
setlocal
cd /d "%~dp0"
echo === Disk Analyzer -- debug runner ===
echo.
echo Python output and errors will appear below.
echo Close the app window to return here.
echo.

where python >nul 2>&1
if %ERRORLEVEL% EQU 0 (
  python analyzer.py --debug
) else (
  py -3 analyzer.py --debug
)

echo.
echo (Process exited with code %ERRORLEVEL%)
pause
