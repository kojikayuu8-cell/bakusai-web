@echo off
REM Windows: ダブルクリック相当 — ローカルみて帳を開く
cd /d "%~dp0.."
set PORT=8765
set URL=http://127.0.0.1:%PORT%/

where python >nul 2>&1
if errorlevel 1 (
  echo Python が必要です
  pause
  exit /b 1
)

curl -fsS "%URL%" >nul 2>&1
if errorlevel 1 (
  start /b "" python -m http.server %PORT% --bind 127.0.0.1 --directory docs
  timeout /t 1 /nobreak >nul
)

start "" "%URL%"
echo みて帳: %URL%
pause
