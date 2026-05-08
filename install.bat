@echo off
setlocal
cd /d "%~dp0"

echo === Disk Analyzer -- installer ===
echo.

where py >nul 2>&1
if %ERRORLEVEL% EQU 0 (
  set "PY=py -3"
) else (
  where python >nul 2>&1
  if %ERRORLEVEL% EQU 0 (
    set "PY=python"
  ) else (
    echo [error] Python 3 not found on PATH.
    echo Install Python 3.10+ from https://www.python.org/downloads/
    echo Make sure to tick "Add Python to PATH" during install.
    pause
    exit /b 1
  )
)

echo Using: %PY%
%PY% --version
echo.

echo Installing dependencies (pywebview, send2trash, psutil)...
%PY% -m pip install --user --upgrade -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
  echo.
  echo [error] pip install failed. Try running this prompt as Administrator,
  echo or run: %PY% -m pip install --user -r requirements.txt
  pause
  exit /b 1
)

echo.
echo === Done ===
echo Launch with run.bat (or debug.bat to see console output).
pause
