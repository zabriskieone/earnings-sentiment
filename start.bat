@echo off
REM EarningsPulse launcher for Windows: double-click this file.
REM First run sets everything up (a few minutes); later runs start in seconds.
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title EarningsPulse

echo.
echo   EarningsPulse - Sentiment ^& health from every quarterly result
echo.

REM ---------------------------------------------------------------- 1. Python 3.10+
if not exist ".venv\Scripts\python.exe" (
  set "PY="
  where py >nul 2>nul && py -3 -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=py -3"
  if not defined PY (
    where python >nul 2>nul && python -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul && set "PY=python"
  )
  if not defined PY (
    echo   Python 3.10 or newer was not found.
    echo   Install Python 3.12 from https://www.python.org/downloads/windows/
    echo   and tick "Add python.exe to PATH" in the installer, then run this file again.
    pause
    exit /b 1
  )
  echo   Creating a private Python environment in .venv ^(first run only^) ...
  !PY! -m venv .venv || (echo   Could not create the environment. & pause & exit /b 1)
)
set "PYV=.venv\Scripts\python.exe"

REM ---------------------------------------------------------------- 2. packages
if not exist ".venv\.finbert" (
  if defined EARNINGSPULSE_FINBERT (
    set "FB=%EARNINGSPULSE_FINBERT%"
  ) else (
    echo   FinBERT is an AI model that reads every sentence for tone ^(more accurate^).
    echo   It downloads about 400 MB once. You can add or switch models later in the app.
    set /p "FB=  Include FinBERT? [Y/n] "
  )
  if /i "!FB:~0,1!"=="n" (echo no> ".venv\.finbert") else (echo yes> ".venv\.finbert")
)
set /p FINBERT=<".venv\.finbert"

if not exist ".venv\.installed" (
  echo.
  echo   [2/6] Installing app packages ^(~150 MB, usually 1-3 minutes^) ...
  "%PYV%" -m pip install --quiet --upgrade pip >nul 2>nul
  "%PYV%" -m pip install --disable-pip-version-check -r requirements.lock || (echo   Package install failed. & pause & exit /b 1)
  "%PYV%" -m pip install --disable-pip-version-check --quiet --no-deps -e . || (echo   Could not install the app itself. & pause & exit /b 1)
  echo done> ".venv\.installed"
)

REM ---------------------------------------------------------------- 3. FinBERT model (once)
if /i "!FINBERT!"=="yes" if not exist ".venv\.model-finbert-onnx" (
  echo.
  echo   [3/6] Downloading the FinBERT model ^(~400 MB, one time^) ...
  "%PYV%" -m earnings_sentiment models download finbert && echo done> ".venv\.model-finbert-onnx"
)

REM ---------------------------------------------------------------- 4. SEC identity
if not defined SEC_USER_AGENT (
  findstr /b /c:"SEC_USER_AGENT=" .env >nul 2>nul || (
    echo.
    echo   The SEC asks apps that download filings for a name and e-mail. It is only sent to sec.gov.
    set "UA="
    set /p "UA=  Your name and e-mail (e.g. Jane Doe jane@example.com), or Enter to skip: "
    if defined UA echo SEC_USER_AGENT="!UA!">> .env
  )
)

REM ---------------------------------------------------------------- 5. the app's screens
if not exist "desktop\dist\index.html" (
  echo.
  where npm >nul 2>nul && (
    echo   [5/6] Building the app screens with Node.js ^(1-2 minutes, once^) ...
    pushd desktop
    call npm ci --no-audit --no-fund >nul && call npx vite build >nul
    popd
  )
  if not exist "desktop\dist\index.html" (
    echo   [5/6] Downloading the app screens ^(~6 MB^) ...
    curl -fsL -o "%TEMP%\EarningsPulse_app.zip" "https://github.com/zabriskieone/earnings-sentiment/releases/latest/download/EarningsPulse_app.zip" || (
      echo   Could not download the app screens. Install Node.js from https://nodejs.org and run this file again.
      pause & exit /b 1)
    curl -fsL -o "%TEMP%\EarningsPulse_SHA256SUMS" "https://github.com/zabriskieone/earnings-sentiment/releases/latest/download/SHA256SUMS" && (
      "%PYV%" -c "import hashlib,sys; w={l.split()[1].lstrip('*'):l.split()[0] for l in open(sys.argv[2]) if l.strip()}.get('EarningsPulse_app.zip'); sys.exit(0 if w==hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest() else 1)" "%TEMP%\EarningsPulse_app.zip" "%TEMP%\EarningsPulse_SHA256SUMS" || (
        echo   The downloaded screens don't match the release's checksum. Please try again.
        pause & exit /b 1)
    )
    "%PYV%" -m zipfile -e "%TEMP%\EarningsPulse_app.zip" desktop\dist || (echo   Could not unpack the app screens. & pause & exit /b 1)
    del "%TEMP%\EarningsPulse_app.zip"
  )
)

REM ---------------------------------------------------------------- 6. launch
if not defined EARNINGSPULSE_PORT set "EARNINGSPULSE_PORT=8765"
"%PYV%" -c "import secrets; print(secrets.token_urlsafe(24))" > "%TEMP%\ep_token.txt"
set /p EARNINGSPULSE_TOKEN=<"%TEMP%\ep_token.txt"
del "%TEMP%\ep_token.txt"
set "URL=http://127.0.0.1:%EARNINGSPULSE_PORT%/?token=%EARNINGSPULSE_TOKEN%"
echo.
echo   [6/6] Starting EarningsPulse on http://127.0.0.1:%EARNINGSPULSE_PORT% ...
echo   The browser opens as soon as it is ready. Keep this window open; close it to stop the app.
echo.
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for($i=0;$i -lt 240;$i++){try{Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:%EARNINGSPULSE_PORT%/api/health' | Out-Null; Start-Process '%URL%'; Write-Host '  EarningsPulse is running at %URL%'; break}catch{Start-Sleep -Milliseconds 500}}"
set "PYTHONUTF8=1"
"%PYV%" -m earnings_sentiment.server --port %EARNINGSPULSE_PORT% --app desktop\dist
pause
